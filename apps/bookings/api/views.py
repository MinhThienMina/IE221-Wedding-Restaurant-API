from datetime import date
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema, inline_serializer
from rest_framework import generics, serializers
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.bookings.api.booking_views import BookingCreationMixin
from apps.users.permissions import IsCustomer, IsManager
from apps.bookings.engine.recommendation import RecommendationEngine
from apps.bookings.exceptions import InvalidRecommendationInputError
from apps.bookings.models import Booking
from apps.bookings.services.recommendation import RecommendationService
from apps.bookings.services.schedule import extend_hold, reschedule
from apps.pricing.exceptions import ActivePolicyNotFoundError, InvalidPricingConfigError


class BookingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Booking
        fields = ["id","code","hall_id","event_date","shift","status","total_amount","deposit_required","hold_expires_at"]


class Pages(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


@extend_schema(
    tags=["Đặt tiệc"],
    parameters=[
        OpenApiParameter(
            name="status",
            type=OpenApiTypes.STR,
            location=OpenApiParameter.QUERY,
            enum=Booking.STATES,
            description="Lọc theo trạng thái đơn đặt tiệc.",
        ),
        OpenApiParameter(
            name="event_date",
            type=OpenApiTypes.DATE,
            location=OpenApiParameter.QUERY,
            description="Lọc theo ngày tổ chức tiệc (YYYY-MM-DD).",
        ),
    ],
)
class BookingList(BookingCreationMixin, generics.ListAPIView):
    permission_classes = [IsCustomer]
    serializer_class = BookingSerializer
    pagination_class = Pages

    def get_queryset(self):
        qs = Booking.objects.order_by("event_date","shift","pk")
        if self.request.user.role == "CUSTOMER":
            qs = qs.filter(customer=self.request.user)
        params = self.request.query_params
        if "status" in params:
            qs = qs.filter(status=serializers.ChoiceField(Booking.STATES).run_validation(params["status"]))
        if "event_date" in params:
            qs = qs.filter(event_date=serializers.DateField().run_validation(params["event_date"]))
        return qs

    def paginate_queryset(self, queryset):
        if not {"page","page_size"}.intersection(self.request.query_params):
            return None
        return super().paginate_queryset(queryset)


@extend_schema(tags=["Quản lý đặt tiệc"], summary="Danh sách toàn bộ đơn đặt tiệc (Manager)")
class ManagerBookings(BookingList):
    permission_classes = [IsManager]
    http_method_names = ["get", "head", "options"]


@extend_schema(
    tags=["Quản lý đặt tiệc"],
    summary="Lịch đặt tiệc theo tháng (Manager)",
    parameters=[
        OpenApiParameter(
            name="month",
            type=OpenApiTypes.STR,
            location=OpenApiParameter.QUERY,
            required=True,
            description="Tháng cần xem theo định dạng YYYY-MM.",
        ),
    ],
)
class MonthlyCalendar(ManagerBookings):
    def get_queryset(self):
        month = self.request.query_params.get("month","")
        try:
            start = date.fromisoformat(month+"-01")
        except ValueError as exc:
            raise serializers.ValidationError({"month":"Dùng YYYY-MM."}) from exc
        return super().get_queryset().filter(event_date__year=start.year,event_date__month=start.month).exclude(status="CANCELLED")


class ExtendHold(APIView):
    permission_classes = [IsManager]

    @extend_schema(
        tags=["Quản lý đặt tiệc"],
        summary="Gia hạn thời gian giữ chỗ HOLD (Manager)",
        request=inline_serializer(
            name="ExtendHoldInput",
            fields={"minutes": serializers.IntegerField(min_value=1, max_value=1440)},
        ),
        responses={200: BookingSerializer},
    )
    def post(self, request, pk):
        minutes = serializers.IntegerField(min_value=1,max_value=1440).run_validation(request.data.get("minutes"))
        return Response(BookingSerializer(extend_hold(pk, minutes)).data)


class RescheduleInput(serializers.Serializer):
    event_date = serializers.DateField()
    shift = serializers.ChoiceField(["LUNCH","DINNER"])


class Reschedule(APIView):
    @extend_schema(
        tags=["Đặt tiệc"],
        summary="Đổi ngày hoặc ca tổ chức tiệc",
        request=RescheduleInput,
        responses={200: BookingSerializer},
    )
    def post(self, request, pk):
        form = RescheduleInput(data=request.data)
        form.is_valid(raise_exception=True)
        d = form.validated_data
        return Response(BookingSerializer(reschedule(request.user,pk,d["event_date"],d["shift"])).data)


class RecommendationServiceItemInput(serializers.Serializer):
    service_id = serializers.IntegerField(min_value=1, max_value=RecommendationEngine.MAX_ID)
    quantity = serializers.IntegerField(min_value=1, max_value=RecommendationEngine.MAX_COUNT)


class BookingRecommendationInput(serializers.Serializer):
    event_date = serializers.DateField()
    shift = serializers.ChoiceField(["LUNCH", "DINNER"])
    table_count = serializers.IntegerField(min_value=1, max_value=RecommendationEngine.MAX_COUNT)
    budget = serializers.IntegerField(min_value=1, max_value=RecommendationEngine.MAX_AMOUNT)
    services = RecommendationServiceItemInput(many=True, required=False, default=list)
    strategy = serializers.ChoiceField(
        RecommendationEngine.STRATEGIES,
        required=False,
        default=RecommendationEngine.STRATEGY_BEST_VALUE,
    )
    limit = serializers.IntegerField(min_value=1, max_value=10, required=False, default=3)


class BookingRecommendationView(APIView):
    """API công khai gợi ý và tối ưu phương án đặt tiệc theo ngày, ca, số bàn và ngân sách."""

    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Đặt tiệc"],
        summary="Gợi ý phương án đặt tiệc tối ưu theo ngân sách",
        request=BookingRecommendationInput,
        responses={
            200: inline_serializer(
                name="BookingRecommendationResponse",
                fields={
                    "query": serializers.JSONField(),
                    "recommendations": serializers.ListField(child=serializers.JSONField()),
                    "alternative_slots": serializers.ListField(child=serializers.JSONField()),
                },
            )
        },
    )
    def post(self, request):
        form = BookingRecommendationInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        try:
            result = RecommendationService.recommend(
                event_date=data["event_date"],
                shift=data["shift"],
                table_count=data["table_count"],
                budget=data["budget"],
                services=data["services"],
                strategy=data["strategy"],
                limit=data["limit"],
            )
        except (InvalidRecommendationInputError, ActivePolicyNotFoundError, InvalidPricingConfigError) as exc:
            raise serializers.ValidationError({"detail": str(exc)}) from exc
        return Response(result)
