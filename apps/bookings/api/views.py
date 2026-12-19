from datetime import date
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


class ManagerBookings(BookingList):
    permission_classes = [IsManager]
    http_method_names = ["get", "head", "options"]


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

    def post(self, request, pk):
        minutes = serializers.IntegerField(min_value=1,max_value=1440).run_validation(request.data.get("minutes"))
        return Response(BookingSerializer(extend_hold(pk, minutes)).data)


class RescheduleInput(serializers.Serializer):
    event_date = serializers.DateField()
    shift = serializers.ChoiceField(["LUNCH","DINNER"])


class Reschedule(APIView):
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
