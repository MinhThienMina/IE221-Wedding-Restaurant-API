from rest_framework import serializers

from apps.payments.models import Payment

MAX_BIGINT = 2**63 - 1


class PaymentSerializer(serializers.ModelSerializer):
    """Serializer danh sách lịch sử giao dịch thanh toán của đơn đặt tiệc."""

    class Meta:
        model = Payment
        fields = ["id", "payment_type", "status", "amount", "method", "paid_at"]


class PaymentActionSerializer(serializers.ModelSerializer):
    """Serializer kết quả trả về sau khi ghi nhận thu cọc, tất toán hoặc hoàn tiền."""

    booking_id = serializers.IntegerField(read_only=True)
    booking_status = serializers.CharField(source="booking.status", read_only=True)
    original_payment_id = serializers.IntegerField(read_only=True)
    recorded_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "booking_id",
            "booking_status",
            "original_payment_id",
            "recorded_by_id",
            "payment_type",
            "method",
            "status",
            "amount",
            "reference",
            "idempotency_key",
            "paid_at",
            "created_at",
        ]


class BasePaymentInputSerializer(serializers.Serializer):
    """Lớp serializer đầu vào dùng chung cho các thao tác ghi nhận giao dịch."""

    amount = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT)
    method = serializers.ChoiceField(choices=["CASH", "BANK_TRANSFER"])
    idempotency_key = serializers.UUIDField()
    reference = serializers.CharField(
        max_length=100,
        required=False,
        allow_null=True,
        allow_blank=True,
        default=None,
    )

    def validate_reference(self, value):
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class DepositInputSerializer(BasePaymentInputSerializer):
    """Dữ liệu đầu vào cho API ghi nhận thu cọc (DEPOSIT)."""


class SettleInputSerializer(BasePaymentInputSerializer):
    """Dữ liệu đầu vào cho API ghi nhận tất toán đợt cuối (FINAL)."""


class RefundInputSerializer(BasePaymentInputSerializer):
    """Dữ liệu đầu vào cho API ghi nhận hoàn tiền (REFUND)."""

    original_payment_id = serializers.IntegerField(min_value=1, max_value=MAX_BIGINT)
