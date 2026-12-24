from django.db.models import Q, Sum
from django.db.models.functions import TruncDate, TruncMonth
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.bookings.models import Booking
from apps.payments.exceptions import IdempotencyConflictError, PaymentError
from apps.payments.models import Payment
from apps.payments.services.payment import PaymentService
from apps.pricing.exceptions import PricingError
from apps.users.permissions import IsManager

from .serializers import (
    DepositInputSerializer,
    PaymentActionSerializer,
    PaymentSerializer,
    RefundInputSerializer,
    SettleInputSerializer,
)


class ConflictAPIException(APIException):
    """Ngoại lệ DRF trả mã HTTP 409 Conflict khi xung đột idempotency_key."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "idempotency_conflict"


class PaymentErrorsMixin:
    """Chuyển đổi các ngoại lệ nghiệp vụ thanh toán sang mã lỗi HTTP chuẩn của API."""

    def handle_exception(self, exc):
        if isinstance(exc, IdempotencyConflictError):
            exc = ConflictAPIException({"detail": str(exc)})
        elif isinstance(exc, (PaymentError, PricingError)):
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
    def get(self, request, pk):
        booking = visible_booking(request.user, pk)
        qs = Payment.objects.filter(booking=booking)
        result = qs.filter(status="SUCCESS").aggregate(**totals())
        net = result["collected"] - result["refunded"]
        return Response(
            dict(**result, net=net, remaining=0 if booking.status == "CANCELLED" else max(0, booking.total_amount - net))
        )


class Revenue(APIView):
    permission_classes = [IsManager]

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

    def post(self, request, pk):
        get_object_or_404(Booking.objects.only("pk"), pk=pk)
        serializer = DepositInputSerializer(data=request.data)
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

    def post(self, request, pk):
        get_object_or_404(Booking.objects.only("pk"), pk=pk)
        serializer = SettleInputSerializer(data=request.data)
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
