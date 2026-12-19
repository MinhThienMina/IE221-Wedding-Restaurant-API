from datetime import timedelta
from uuid import uuid4

from django.core.exceptions import ValidationError as ModelValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.bookings.engine.availability import AvailabilityEngine
from apps.bookings.models import Booking, BookingServiceLine
from apps.bookings.exceptions import BookingError, BookingStateError, SlotConflictError
from apps.catalog.models import ExtraService, Hall, MenuPackage
from apps.catalog.services.catalog import validate_menu, validate_price
from apps.payments.models import Payment
from apps.pricing.engine.pricing import PricingEngine
from apps.pricing.models import Promotion
from apps.pricing.services.policies import get_active_policy
from apps.users.models import User


class BookingService:
    PRICE_FIELDS = (
        "menu_unit_price", "menu_subtotal", "service_subtotal", "surcharge_amount",
        "discount_amount", "total_amount", "deposit_required",
    )

    @staticmethod
    def _load_services(items):
        quantities = {}
        for item in items:
            service_id = item["service_id"]
            quantity = item["quantity"]
            if service_id in quantities:
                raise BookingError("Dịch vụ cộng thêm không được trùng.")
            if type(quantity) is not int or not 1 <= quantity <= 2**31 - 1:
                raise BookingError("Số lượng dịch vụ cộng thêm phải là số nguyên dương hợp lệ.")
            quantities[service_id] = quantity

        services = ExtraService.objects.filter(is_active=True).in_bulk(quantities)
        if len(services) != len(quantities):
            raise BookingError("Có dịch vụ cộng thêm không tồn tại hoặc đã ngừng cung cấp.")
        return [(services[pk], quantity) for pk, quantity in quantities.items()]

    @classmethod
    def _prepare_quote(cls, hall, event_date, shift, table_count, menu_package_id, services, promotion_code=None):
        if event_date < timezone.localdate():
            raise BookingError("Ngày tổ chức tiệc không được ở trong quá khứ.")
        if shift not in ("LUNCH", "DINNER"):
            raise BookingError("Ca tiệc không hợp lệ.")
        if not hall.min_tables <= table_count <= hall.max_tables:
            raise BookingError("Số bàn nằm ngoài sức chứa của sảnh.")

        menu = MenuPackage.objects.filter(pk=menu_package_id, is_active=True).first()
        if menu is None:
            raise BookingError("Gói thực đơn không tồn tại hoặc đã ngừng cung cấp.")
        service_pairs = cls._load_services(services)
        policy = get_active_policy()
        promotion = None
        if promotion_code:
            promotion = Promotion.objects.filter(code=promotion_code, is_active=True).first()
            if promotion is None:
                raise BookingError("Mã khuyến mãi không tồn tại hoặc đã ngừng áp dụng.")

        try:
            validate_menu(menu.price_config)
            for service, _ in service_pairs:
                validate_price(service.price_config, "unit_price")
            quote = PricingEngine.calculate(
                menu_package=menu,
                services=service_pairs,
                table_count=table_count,
                event_date=event_date,
                shift=shift,
                policy=policy,
                promotion=promotion,
                hall=hall,
            )
        except (ModelValidationError, KeyError, TypeError, ArithmeticError) as exc:
            raise BookingError("Cấu hình giá của đơn đặt tiệc không hợp lệ.") from exc

        if promotion and quote["pricing_snapshot"]["promotion"] is None:
            raise BookingError("Đơn chưa đáp ứng điều kiện áp dụng mã khuyến mãi.")
        subtotal = quote["menu_subtotal"] + quote["service_subtotal"] + quote["surcharge_amount"]
        max_amount = 2**63 - 1
        if not 0 < quote["deposit_required"] <= quote["total_amount"] <= subtotal <= max_amount:
            raise BookingError("Tổng tiền hoặc tiền cọc không hợp lệ.")
        if any(line["unit_price"] > max_amount for line in quote["services"]):
            raise BookingError("Đơn giá dịch vụ cộng thêm vượt giới hạn.")
        return menu, policy, promotion, quote

    @classmethod
    def quote(cls, hall_id, event_date, shift, table_count, menu_package_id, services, promotion_code=None):
        hall = cls._active_hall(Hall.objects.all(), hall_id)
        _, _, _, quote = cls._prepare_quote(
            hall, event_date, shift, table_count, menu_package_id, services, promotion_code
        )
        return quote

    @staticmethod
    def _active_hall(queryset, hall_id):
        hall = queryset.filter(pk=hall_id, is_active=True).first()
        if hall is None:
            raise BookingError("Sảnh không tồn tại hoặc đã ngừng sử dụng.")
        return hall

    @staticmethod
    def _hold_expiry(policy):
        hours = policy.config.get("hold_hours")
        if type(hours) is not int or hours <= 0:
            raise BookingError("Chính sách giá chưa có thời hạn giữ chỗ hợp lệ.")
        try:
            return timezone.now() + timedelta(hours=hours)
        except OverflowError as exc:
            raise BookingError("Thời hạn giữ chỗ vượt giới hạn.") from exc

    @classmethod
    def _apply_quote(cls, booking, menu, policy, promotion, quote):
        booking.menu_package = menu
        booking.pricing_policy = policy
        booking.promotion = promotion
        for field in cls.PRICE_FIELDS:
            setattr(booking, field, quote[field])
        booking.pricing_snapshot = quote["pricing_snapshot"]

    @staticmethod
    def _save_service_lines(booking, lines):
        BookingServiceLine.objects.bulk_create([
            BookingServiceLine(
                booking=booking,
                service_id=line["service_id"],
                service_name_snapshot=line["name"],
                service_unit_snapshot=line["unit"],
                quantity=line["quantity"],
                unit_price=line["unit_price"],
                line_total=line["line_total"],
            )
            for line in lines
        ])

    @classmethod
    @transaction.atomic
    def create_hold(cls, customer, data):
        # Khóa sảnh trước bản ghi đặt tiệc, cùng thứ tự với reschedule().
        hall = cls._active_hall(Hall.objects.select_for_update(), data["hall_id"])
        event_date, shift = data["event_date"], data["shift"]
        if not AvailabilityEngine.check_slot(hall.pk, event_date, shift):
            raise SlotConflictError()

        prepared = cls._prepare_quote(
            hall, event_date, shift, data["table_count"], data["menu_package_id"],
            data.get("services", []), data.get("promotion_code"),
        )
        menu, policy, promotion, quote = prepared
        booking = Booking(
            code=f"BK-{uuid4().hex[:26].upper()}",
            customer=customer, hall=hall, event_date=event_date, shift=shift,
            table_count=data["table_count"], contact_name=data["contact_name"], contact_phone=data["contact_phone"],
            hold_expires_at=cls._hold_expiry(policy),
        )
        cls._apply_quote(booking, menu, policy, promotion, quote)
        try:
            booking.save(force_insert=True)
        except IntegrityError as exc:
            if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) == "uq_booking_active_slot":
                raise SlotConflictError() from exc
            raise
        cls._save_service_lines(booking, quote["services"])
        return booking

    @staticmethod
    def _require_active_hold(booking):
        if (
            booking.status != "HOLD"
            or booking.hold_expires_at <= timezone.now()
            or booking.event_date < timezone.localdate()
        ):
            raise BookingStateError("Đơn không còn trong thời hạn giữ chỗ.")

    @classmethod
    @transaction.atomic
    def update_hold(cls, customer, pk, data):
        booking = get_object_or_404(Booking.objects.select_for_update(), pk=pk, customer=customer)
        cls._require_active_hold(booking)
        if "services" in data:
            services = data["services"]
        else:
            services = list(booking.bookingserviceline_set.values("service_id", "quantity"))
        promotion_code = booking.promotion.code if booking.promotion_id else None
        hall = cls._active_hall(Hall.objects.all(), booking.hall_id)
        table_count = data.get("table_count", booking.table_count)
        menu, policy, promotion, quote = cls._prepare_quote(
            hall, booking.event_date, booking.shift, table_count,
            data.get("menu_package_id", booking.menu_package_id),
            services, data.get("promotion_code", promotion_code),
        )
        booking.table_count = table_count
        booking.contact_name = data.get("contact_name", booking.contact_name)
        booking.contact_phone = data.get("contact_phone", booking.contact_phone)
        cls._apply_quote(booking, menu, policy, promotion, quote)
        booking.save()
        booking.bookingserviceline_set.all().delete()
        cls._save_service_lines(booking, quote["services"])
        return booking

    @staticmethod
    def _mark_cancelled(booking, reason, now):
        booking.status = "CANCELLED"
        booking.cancelled_at = now
        booking.cancellation_reason = reason
        booking.save(update_fields=["status", "cancelled_at", "cancellation_reason", "updated_at"])

    @classmethod
    @transaction.atomic
    def delete_hold(cls, customer, pk):
        booking = get_object_or_404(Booking.objects.select_for_update(), pk=pk, customer=customer)
        cls._require_active_hold(booking)
        cls._mark_cancelled(booking, "Khách hủy giữ chỗ", timezone.now())

    @staticmethod
    @transaction.atomic
    def confirm_booking(pk):
        booking = get_object_or_404(Booking.objects.select_for_update(), pk=pk)
        if booking.status != "DEPOSITED":
            raise BookingStateError("Chỉ xác nhận được đơn đã đặt cọc.")
        booking.status = "CONFIRMED"
        booking.save(update_fields=["status", "updated_at"])
        return booking

    @classmethod
    @transaction.atomic
    def cancel_booking(cls, user, pk, reason):
        queryset = Booking.objects.select_for_update()
        allowed_states = ("HOLD", "DEPOSITED", "CONFIRMED")
        if user.role == User.Role.CUSTOMER:
            queryset = queryset.filter(customer=user)
            allowed_states = ("HOLD", "DEPOSITED")
        booking = get_object_or_404(queryset, pk=pk)
        if booking.status not in allowed_states:
            raise BookingStateError("Trạng thái đơn không cho phép hủy.")

        now = timezone.now()
        if booking.status == "HOLD" and booking.hold_expires_at <= now:
            raise BookingStateError("Đơn giữ chỗ đã hết hạn.")

        amounts = Payment.objects.filter(booking=booking, status="SUCCESS").aggregate(
            collected=Sum("amount", filter=Q(payment_type__in=("DEPOSIT", "FINAL")), default=0),
            refunded=Sum("amount", filter=Q(payment_type="REFUND"), default=0),
        )
        refundable = PricingEngine.calculate_refundable_amount(
            booking.pricing_snapshot,
            booking.event_date,
            timezone.localdate(now),
            max(0, amounts["collected"] - amounts["refunded"]),
        )
        cls._mark_cancelled(booking, reason, now)
        return {"status": booking.status, "refundable_amount": refundable}
