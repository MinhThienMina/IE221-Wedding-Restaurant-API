from django.db.models import Q, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.bookings.models import Booking
from apps.payments.exceptions import IdempotencyConflictError, PaymentError
from apps.payments.models import Payment
from apps.payments.services.payment import PaymentService
from apps.pricing.exceptions import PricingError
from apps.users.permissions import IsManager

from .serializers import (
    PaymentActionSerializer,
    PaymentInputSerializer,
    PaymentSerializer,
    RefundInputSerializer,
)


class PaymentErrorsMixin:
    """Chuyển đổi các ngoại lệ nghiệp vụ thanh toán sang mã lỗi HTTP chuẩn của API."""

    def handle_exception(self, exc):
        if isinstance(exc, IdempotencyConflictError):
            return Response(
                {"code": exc.code, "detail": str(exc)},
                status=status.HTTP_409_CONFLICT,
            )
        if isinstance(exc, (PaymentError, PricingError)):
            exc = ValidationError({"detail": str(exc)})
        return super().handle_exception(exc)


def visible_booking(user, pk):
    qs = Booking.objects.all()
    if user.role == "CUSTOMER":
        qs = qs.filter(customer=user)
    return get_object_or_404(qs, pk=pk)


def totals():
    return dict(
        collected=Sum("amount", filter=Q(payment_type__in=["DEPOSIT", "FINAL"]), default=0),
        refunded=Sum("amount", filter=Q(payment_type="REFUND"), default=0),
    )


class PaymentList(APIView):
    @extend_schema(
        tags=["Thanh toán & Doanh thu"],
        summary="Lịch sử giao dịch của một đơn đặt tiệc",
        parameters=[
            OpenApiParameter(
                name="payment_type",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                enum=["DEPOSIT", "FINAL", "REFUND"],
            ),
            OpenApiParameter(
                name="status",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                enum=["PENDING", "SUCCESS", "FAILED"],
            ),
        ],
        responses={200: PaymentSerializer(many=True)},
    )
    def get(self, request, pk):
        qs = Payment.objects.filter(booking=visible_booking(request.user, pk))
        for key in ["payment_type", "status"]:
            if key in request.query_params:
                value = serializers.ChoiceField(Payment._meta.get_field(key).choices).run_validation(
                    request.query_params[key]
                )
                qs = qs.filter(**{key: value})
        return Response(PaymentSerializer(qs.order_by("pk"), many=True).data)


class Summary(APIView):
    @extend_schema(
        tags=["Thanh toán & Doanh thu"],
        summary="Tổng hợp thu, hoàn và số tiền còn lại của đơn đặt tiệc",
        responses={
            200: inline_serializer(
                name="PaymentSummaryResponse",
                fields={
                    "collected": serializers.IntegerField(),
                    "refunded": serializers.IntegerField(),
                    "net": serializers.IntegerField(),
                    "remaining": serializers.IntegerField(),
                },
            )
        },
    )
    def get(self, request, pk):
        booking = visible_booking(request.user, pk)
        result = PaymentService.successful_totals(booking)
        remaining = 0 if booking.status == "CANCELLED" else max(0, booking.total_amount - result["net"])
        return Response({**result, "remaining": remaining})


class Revenue(APIView):
    permission_classes = [IsManager]

    @extend_schema(
        tags=["Thanh toán & Doanh thu"],
        summary="Báo cáo doanh thu thực thu theo ngày hoặc tháng (Manager)",
        parameters=[
            OpenApiParameter(
                name="period",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                enum=["day", "month"],
                description="Kỳ gom nhóm doanh thu (mặc định day).",
            ),
            OpenApiParameter(
                name="start",
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
                description="Ngày bắt đầu lọc (YYYY-MM-DD).",
            ),
            OpenApiParameter(
                name="end",
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
                description="Ngày kết thúc lọc (YYYY-MM-DD).",
            ),
        ],
        responses={
            200: inline_serializer(
                name="RevenueItemResponse",
                fields={
                    "period": serializers.CharField(),
                    "collected": serializers.IntegerField(),
                    "refunded": serializers.IntegerField(),
                    "net": serializers.IntegerField(),
                },
                many=True,
            )
        },
    )
    def get(self, request):
        params = request.query_params
        period = serializers.ChoiceField(["day", "month"]).run_validation(params.get("period", "day"))
        qs = Payment.objects.filter(status="SUCCESS")
        for key, lookup in [("start", "paid_at__date__gte"), ("end", "paid_at__date__lte")]:
            if key in params:
                qs = qs.filter(**{lookup: serializers.DateField().run_validation(params[key])})
        bucket = TruncDate("paid_at") if period == "day" else TruncMonth("paid_at")
        rows = qs.annotate(bucket=bucket).values("bucket").annotate(**totals()).order_by("bucket")
        return Response(
            [
                dict(
                    period=r["bucket"].strftime("%Y-%m-%d" if period == "day" else "%Y-%m"),
                    collected=r["collected"],
                    refunded=r["refunded"],
                    net=r["collected"] - r["refunded"],
                )
                for r in rows
            ]
        )


class RecordDepositView(PaymentErrorsMixin, APIView):
    """POST /api/v1/manager/bookings/{id}/deposit/ — Ghi nhận thu cọc cho đơn HOLD."""

    permission_classes = [IsManager]

    @extend_schema(
        tags=["Thanh toán & Doanh thu"],
        summary="Ghi nhận thu cọc (HOLD -> DEPOSITED, chống thu trùng idempotency_key)",
        request=PaymentInputSerializer,
        responses={201: PaymentActionSerializer, 200: PaymentActionSerializer},
    )
    def post(self, request, pk):
        get_object_or_404(Booking.objects.only("pk"), pk=pk)
        serializer = PaymentInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment, created = PaymentService.record_deposit(
            manager=request.user,
            booking_id=pk,
            **serializer.validated_data,
        )
        response_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(PaymentActionSerializer(payment).data, status=response_status)


class SettleBookingView(PaymentErrorsMixin, APIView):
    """POST /api/v1/manager/bookings/{id}/settle/ — Ghi nhận tất toán đợt cuối cho đơn CONFIRMED."""

    permission_classes = [IsManager]

    @extend_schema(
        tags=["Thanh toán & Doanh thu"],
        summary="Ghi nhận tất toán đợt cuối (CONFIRMED -> COMPLETED)",
        request=PaymentInputSerializer,
        responses={201: PaymentActionSerializer, 200: PaymentActionSerializer},
    )
    def post(self, request, pk):
        get_object_or_404(Booking.objects.only("pk"), pk=pk)
        serializer = PaymentInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment, created = PaymentService.settle(
            manager=request.user,
            booking_id=pk,
            **serializer.validated_data,
        )
        response_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(PaymentActionSerializer(payment).data, status=response_status)


class RefundPaymentView(PaymentErrorsMixin, APIView):
    """POST /api/v1/manager/bookings/{id}/refund/ — Ghi nhận hoàn tiền cho đơn CANCELLED."""

    permission_classes = [IsManager]

    @extend_schema(
        tags=["Thanh toán & Doanh thu"],
        summary="Ghi nhận hoàn tiền cho đơn đã hủy theo hạn mức pricing_snapshot",
        request=RefundInputSerializer,
        responses={201: PaymentActionSerializer, 200: PaymentActionSerializer},
    )
    def post(self, request, pk):
        get_object_or_404(Booking.objects.only("pk"), pk=pk)
        serializer = RefundInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment, created = PaymentService.refund(
            manager=request.user,
            booking_id=pk,
            **serializer.validated_data,
        )
        response_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(PaymentActionSerializer(payment).data, status=response_status)
