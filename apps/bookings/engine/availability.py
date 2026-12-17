from django.db.models import Exists, F, OuterRef
from django.utils import timezone

from apps.bookings.models import Booking
from apps.catalog.models import Hall


class AvailabilityEngine:
    @staticmethod
    def expire_holds(hall_id=None, event_date=None, shift=None, *, now=None):
        """Chuyển các đơn giữ chỗ đã hết hạn sang trạng thái hủy."""
        now = now if now is not None else timezone.now()
        scope = {
            field: value
            for field, value in (("hall_id", hall_id), ("event_date", event_date), ("shift", shift))
            if value is not None
        }
        return Booking.objects.filter(status="HOLD", hold_expires_at__lte=now, **scope).update(
            status="CANCELLED",
            cancelled_at=now,
            cancellation_reason="Hết hạn giữ chỗ",
            updated_at=now,
        )

    @classmethod
    def check_slot(cls, hall_id, event_date, shift):
        """Kiểm tra một ca của sảnh sau khi giải phóng lượt giữ chỗ hết hạn."""
        cls.expire_holds(hall_id, event_date, shift)
        occupied = Booking.objects.filter(
            hall_id=hall_id, event_date=event_date, shift=shift
        ).exclude(status="CANCELLED").exists()
        return not occupied and Hall.objects.filter(pk=hall_id, is_active=True).exists()

    @classmethod
    def list_availability(cls, event_date, shift):
        cls.expire_holds(event_date=event_date, shift=shift)
        occupied = Booking.objects.filter(
            hall_id=OuterRef("pk"), event_date=event_date, shift=shift
        ).exclude(status="CANCELLED")
        return list(
            Hall.objects.filter(is_active=True)
            .annotate(hall_id=F("pk"), available=~Exists(occupied))
            .order_by("pk")
            .values("hall_id", "available")
        )
