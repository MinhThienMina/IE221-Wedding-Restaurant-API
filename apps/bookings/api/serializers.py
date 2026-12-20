from rest_framework import serializers

from apps.bookings.models import Booking, BookingServiceLine

MAX_ID = 2**63 - 1
MAX_COUNT = 2**31 - 1


class AvailabilityInput(serializers.Serializer):
    event_date = serializers.DateField()
    shift = serializers.ChoiceField(choices=Booking._meta.get_field("shift").choices)


class ServiceInput(serializers.Serializer):
    service_id = serializers.IntegerField(min_value=1, max_value=MAX_ID)
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_COUNT)


class QuoteInput(AvailabilityInput):
    hall_id = serializers.IntegerField(min_value=1, max_value=MAX_ID)
    menu_package_id = serializers.IntegerField(min_value=1, max_value=MAX_ID)
    table_count = serializers.IntegerField(min_value=1, max_value=MAX_COUNT)
    services = ServiceInput(many=True, required=False, default=list)
    promotion_code = serializers.CharField(max_length=30, required=False, allow_null=True, allow_blank=True)


class CreateHoldInput(QuoteInput):
    contact_name = serializers.CharField(max_length=150)
    contact_phone = serializers.CharField(max_length=20)


class UpdateHoldInput(serializers.Serializer):
    table_count = serializers.IntegerField(min_value=1, max_value=MAX_COUNT, required=False)
    menu_package_id = serializers.IntegerField(min_value=1, max_value=MAX_ID, required=False)
    services = ServiceInput(many=True, required=False)
    promotion_code = serializers.CharField(max_length=30, required=False, allow_null=True, allow_blank=True)
    contact_name = serializers.CharField(max_length=150, required=False)
    contact_phone = serializers.CharField(max_length=20, required=False)

    def validate(self, attrs):
        if {"hall_id", "event_date", "shift"}.intersection(self.initial_data):
            raise serializers.ValidationError("Dùng API reschedule để đổi ngày hoặc ca tiệc. Không thể đổi sảnh.")
        if not attrs:
            raise serializers.ValidationError("Cần gửi ít nhất một trường có thể cập nhật.")
        return attrs


class CancelBookingInput(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class BookingServiceLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = BookingServiceLine
        fields = (
            "service_id", "quantity", "service_name_snapshot", "service_unit_snapshot", "unit_price", "line_total",
        )


class BookingDetailSerializer(serializers.ModelSerializer):
    services = BookingServiceLineSerializer(source="bookingserviceline_set", many=True, read_only=True)

    class Meta:
        model = Booking
        fields = (
            "id", "code", "hall_id", "menu_package_id", "promotion_id", "event_date", "shift",
            "table_count", "contact_name", "contact_phone", "status", "hold_expires_at",
            "menu_unit_price", "menu_subtotal", "service_subtotal", "surcharge_amount",
            "discount_amount", "total_amount", "deposit_required", "cancelled_at", "cancellation_reason", "services",
        )
