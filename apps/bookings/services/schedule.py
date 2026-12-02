from datetime import date, timedelta
from decimal import Decimal
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from apps.bookings.models import Booking
from apps.catalog.models import Hall
from apps.pricing.engine.pricing import money, promotion_discount


@transaction.atomic
def extend_hold(pk, minutes):
    booking = get_object_or_404(Booking.objects.select_for_update(), pk=pk)
    if booking.status != "HOLD" or booking.hold_expires_at <= timezone.now() or booking.event_date < timezone.localdate():
        raise ValidationError({"detail": "Đơn không còn trong thời hạn giữ chỗ."})
    booking.hold_expires_at += timedelta(minutes=minutes)
    booking.save(update_fields=["hold_expires_at", "updated_at"])
    return booking


@transaction.atomic
def reschedule(user, pk, day, shift):
    qs = Booking.objects.all()
    if user.role == "CUSTOMER":
        qs = qs.filter(customer=user)
    hall_id = get_object_or_404(qs.only("hall_id"), pk=pk).hall_id
    # Khóa sảnh trước đơn, cùng thứ tự với luồng giữ chỗ.
    get_object_or_404(Hall.objects.select_for_update(), pk=hall_id)
    booking = get_object_or_404(qs.select_for_update(), pk=pk, hall_id=hall_id)
    now = timezone.now()
    today = timezone.localdate(now)
    if min(day, booking.event_date) < today or booking.status not in ("HOLD", "DEPOSITED") or (
        booking.status == "HOLD" and booking.hold_expires_at <= now
    ):
        raise ValidationError({"detail": "Ngày hoặc trạng thái đơn không cho phép đổi lịch."})
    slot = Booking.objects.filter(hall_id=booking.hall_id, event_date=day, shift=shift).exclude(pk=pk)
    slot.filter(status="HOLD", hold_expires_at__lte=now).update(status="CANCELLED", cancelled_at=now, cancellation_reason="Hết hạn giữ chỗ", updated_at=now)
    if slot.exclude(status="CANCELLED").exists():
        raise ValidationError({"code": "slot_conflict", "detail": "Sảnh đã có tiệc trong ca này."})
    snapshot = booking.pricing_snapshot.copy()
    try:
        policy = snapshot["policy"]
        day_rate = policy["holiday_rate"] if day.isoformat() in policy["holiday_dates"] else (
            policy["weekend_rate"] if day.weekday() in policy["weekend_weekdays"] else "0"
        )
        rate = Decimal(str(day_rate)) + Decimal(str(policy["shift_rates"][shift]))
        surcharge = money(booking.menu_subtotal * rate)
        subtotal = booking.menu_subtotal + booking.service_subtotal + surcharge
        discount = 0
        if booking.promotion_id:
            promo = snapshot["promotion"]
            discount = promotion_discount(promo["rules"], date.fromisoformat(promo["start_date"]),
                date.fromisoformat(promo["end_date"]), day, subtotal, booking.table_count) or 0
        total = subtotal - discount
        deposit = money(total * Decimal(str(policy["deposit_rate"])))
    except (KeyError, ValueError, TypeError, ArithmeticError) as exc:
        raise ValidationError({"detail": "Bản chụp giá không đủ để đổi lịch."}) from exc
    if deposit <= 0 or total < deposit:
        raise ValidationError({"detail": "Giá hoặc mức cọc không hợp lệ."})
    if booking.status == "DEPOSITED":
        if total < booking.deposit_required:
            raise ValidationError({"detail": "Giá mới thấp hơn số tiền đã cọc."})
        deposit = booking.deposit_required
    booking.event_date, booking.shift = day, shift
    booking.surcharge_amount, booking.discount_amount = surcharge, discount
    booking.total_amount, booking.deposit_required = total, deposit
    snapshot.update(event_date=day.isoformat(), shift=shift, surcharge_amount=surcharge,
                    discount_amount=discount, total_amount=total, deposit_required=deposit)
    booking.pricing_snapshot = snapshot
    try:
        booking.save()
    except IntegrityError as exc:
        if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) == "uq_booking_active_slot":
            raise ValidationError({"code": "slot_conflict", "detail": "Sảnh đã có tiệc trong ca này."}) from exc
        raise
    return booking
