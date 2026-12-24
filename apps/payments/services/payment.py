from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.bookings.models import Booking
from apps.payments.exceptions import (
    IdempotencyConflictError,
    PaymentAmountError,
    PaymentError,
    PaymentStateError,
)
from apps.payments.models import Payment
from apps.pricing.engine.pricing import PricingEngine


class PaymentService:
    """Service điều phối ghi nhận thu cọc, tất toán đợt cuối và hoàn tiền trong transaction."""

    VALID_METHODS = ("CASH", "BANK_TRANSFER")
    MAX_BIGINT = 2**63 - 1

    @classmethod
    def _normalize_idempotency_key(cls, idempotency_key) -> str:
        """Kiểm tra và chuẩn hóa idempotency_key về chuỗi UUID viết thường 36 ký tự."""
        if isinstance(idempotency_key, UUID):
            return str(idempotency_key)
        if not isinstance(idempotency_key, str) or not idempotency_key.strip():
            raise PaymentError("Mã idempotency_key phải là UUID hợp lệ.")
        try:
            return str(UUID(idempotency_key.strip()))
        except ValueError as exc:
            raise PaymentError("Mã idempotency_key phải là UUID hợp lệ.") from exc

    @classmethod
    def _normalize_amount(cls, amount, label="Số tiền giao dịch") -> int:
        """Kiểm tra số tiền phải là số nguyên dương trong phạm vi BIGINT của PostgreSQL."""
        if type(amount) is not int or not 1 <= amount <= cls.MAX_BIGINT:
            raise PaymentAmountError(f"{label} phải là số nguyên dương hợp lệ.")
        return amount

    @classmethod
    def _normalize_method(cls, method: str) -> str:
        """Kiểm tra phương thức thanh toán nằm trong danh sách hỗ trợ."""
        if method not in cls.VALID_METHODS:
            raise PaymentError("Phương thức thanh toán không hợp lệ.")
        return method

    @staticmethod
    def _normalize_reference(reference):
        """Chuẩn hóa mã tham chiếu tùy chọn: chuỗi rỗng đổi về None để tránh đụng ràng buộc UNIQUE."""
        if reference is None:
            return None
        if not isinstance(reference, str):
            raise PaymentError("Mã tham chiếu giao dịch không hợp lệ.")
        cleaned = reference.strip()
        if not cleaned:
            return None
        if len(cleaned) > 100:
            raise PaymentError("Mã tham chiếu giao dịch tối đa 100 ký tự.")
        return cleaned

    @staticmethod
    def _matches_idempotent_payload(
        existing: Payment,
        *,
        booking_id: int,
        payment_type: str,
        amount: int,
        method: str,
        original_payment_id,
        reference,
    ) -> bool:
        """Đối chiếu giao dịch đã lưu theo idempotency_key với payload gửi lại (bao gồm reference)."""
        return (
            existing.booking_id == booking_id
            and existing.payment_type == payment_type
            and existing.amount == amount
            and existing.method == method
            and existing.original_payment_id == original_payment_id
            and existing.reference == reference
        )

    @classmethod
    def _find_idempotent_payment(
        cls,
        *,
        idempotency_key: str,
        booking_id: int,
        payment_type: str,
        amount: int,
        method: str,
        original_payment_id=None,
        reference=None,
    ):
        """Trả giao dịch đã lưu nếu trùng khóa và trùng nội dung; khác nội dung báo 409."""
        existing = Payment.objects.select_related("booking").filter(idempotency_key=idempotency_key).first()
        if existing is None:
            return None
        if cls._matches_idempotent_payload(
            existing,
            booking_id=booking_id,
            payment_type=payment_type,
            amount=amount,
            method=method,
            original_payment_id=original_payment_id,
            reference=reference,
        ):
            return existing
        raise IdempotencyConflictError("Khóa idempotency_key đã được dùng cho một giao dịch khác.")

    @classmethod
    def _check_replay_before_lock(
        cls,
        *,
        idempotency_key: str,
        booking_id: int,
        payment_type: str,
        amount: int,
        method: str,
        original_payment_id=None,
        reference=None,
    ):
        """Kiểm tra nhanh replay cùng idempotency_key trước khi khóa Booking để tránh chờ khóa khi retry."""
        existing = Payment.objects.select_related("booking").filter(idempotency_key=idempotency_key).first()
        if existing is None or existing.booking_id != booking_id:
            # Nếu booking_id khác, đi tiếp vào trong lock để bảo đảm trả 404 nếu booking_id không tồn tại.
            return None
        if cls._matches_idempotent_payload(
            existing,
            booking_id=booking_id,
            payment_type=payment_type,
            amount=amount,
            method=method,
            original_payment_id=original_payment_id,
            reference=reference,
        ):
            return existing
        raise IdempotencyConflictError("Khóa idempotency_key đã được dùng cho một giao dịch khác.")

    @staticmethod
    def successful_totals(booking) -> dict:
        """Tính tổng thu, tổng hoàn và thực thu của các giao dịch SUCCESS trên một đơn đặt tiệc."""
        booking_id = booking.pk if isinstance(booking, Booking) else booking
        totals = Payment.objects.filter(booking_id=booking_id, status="SUCCESS").aggregate(
            collected=Sum("amount", filter=Q(payment_type__in=("DEPOSIT", "FINAL")), default=0),
            refunded=Sum("amount", filter=Q(payment_type="REFUND"), default=0),
        )
        totals["net"] = totals["collected"] - totals["refunded"]
        return totals

    @staticmethod
    def refundable_balance(booking: Booking, cancelled_at) -> int:
        """Tính hạn mức còn được phép hoàn từ pricing_snapshot tại thời điểm hủy đơn (dùng chung cho hủy và hoàn)."""
        if cancelled_at is None:
            return 0

        # Tách các khoản hoàn trước và từ thời điểm hủy để đồng bộ giữa cancel_booking() và refund().
        totals = Payment.objects.filter(booking=booking, status="SUCCESS").aggregate(
            collected=Sum("amount", filter=Q(payment_type__in=("DEPOSIT", "FINAL")), default=0),
            refunded_before_cancel=Sum(
                "amount",
                filter=Q(payment_type="REFUND", paid_at__lt=cancelled_at),
                default=0,
            ),
            refunded_after_cancel=Sum(
                "amount",
                filter=Q(payment_type="REFUND", paid_at__gte=cancelled_at),
                default=0,
            ),
        )
        net_at_cancel = max(0, totals["collected"] - totals["refunded_before_cancel"])
        max_refundable = PricingEngine.calculate_refundable_amount(
            booking.pricing_snapshot,
            booking.event_date,
            timezone.localdate(cancelled_at),
            net_at_cancel,
        )
        return max(0, max_refundable - totals["refunded_after_cancel"])

    @classmethod
    def _insert_payment(
        cls,
        *,
        booking: Booking,
        manager,
        payment_type: str,
        amount: int,
        method: str,
        idempotency_key: str,
        paid_at,
        original_payment=None,
        reference=None,
    ):
        """Ghi bản ghi Payment trong savepoint để xử lý an toàn xung đột đồng thời trên DB."""
        payment = Payment(
            booking=booking,
            recorded_by=manager,
            original_payment=original_payment,
            payment_type=payment_type,
            method=method,
            status="SUCCESS",
            amount=amount,
            reference=reference,
            idempotency_key=idempotency_key,
            paid_at=paid_at,
        )
        try:
            with transaction.atomic():
                payment.save(force_insert=True)
            return payment, True
        except IntegrityError as exc:
            # Kiểm tra trước trường hợp hai request đồng thời dùng cùng idempotency_key trên hai đơn khác nhau.
            original_payment_id = original_payment.pk if original_payment is not None else None
            existing = cls._find_idempotent_payment(
                idempotency_key=idempotency_key,
                booking_id=booking.pk,
                payment_type=payment_type,
                amount=amount,
                method=method,
                original_payment_id=original_payment_id,
                reference=reference,
            )
            if existing is not None:
                return existing, False

            constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) or ""
            if constraint == "single_successful_collection":
                raise PaymentStateError("Đơn đặt tiệc đã ghi nhận loại giao dịch thu tiền này.") from exc
            if "reference" in constraint or (
                reference is not None and Payment.objects.filter(reference=reference).exists()
            ):
                raise PaymentError("Mã tham chiếu giao dịch đã tồn tại.") from exc
            raise

    @classmethod
    def record_deposit(cls, manager, booking_id, amount, method, idempotency_key, reference=None):
        """Ghi nhận thu cọc và chuyển Booking từ HOLD sang DEPOSITED trong cùng transaction."""
        normalized_amount = cls._normalize_amount(amount, "Số tiền cọc")
        normalized_method = cls._normalize_method(method)
        normalized_key = cls._normalize_idempotency_key(idempotency_key)
        normalized_reference = cls._normalize_reference(reference)

        replayed = cls._check_replay_before_lock(
            idempotency_key=normalized_key,
            booking_id=booking_id,
            payment_type="DEPOSIT",
            amount=normalized_amount,
            method=normalized_method,
            original_payment_id=None,
            reference=normalized_reference,
        )
        if replayed is not None:
            return replayed, False

        expired_hold = False
        with transaction.atomic():
            booking = get_object_or_404(Booking.objects.select_for_update(), pk=booking_id)
            existing = cls._find_idempotent_payment(
                idempotency_key=normalized_key,
                booking_id=booking.pk,
                payment_type="DEPOSIT",
                amount=normalized_amount,
                method=normalized_method,
                original_payment_id=None,
                reference=normalized_reference,
            )
            if existing is not None:
                return existing, False

            now = timezone.now()
            if booking.status == "HOLD" and (
                booking.hold_expires_at <= now or booking.event_date < timezone.localdate(now)
            ):
                # Hủy HOLD hết hạn hoặc quá ngày tiệc và commit trước khi trả lỗi 400 để giải phóng lịch sảnh.
                booking.status = "CANCELLED"
                booking.cancelled_at = now
                booking.cancellation_reason = "Hết hạn giữ chỗ"
                booking.save(update_fields=["status", "cancelled_at", "cancellation_reason", "updated_at"])
                expired_hold = True
            else:
                if booking.status != "HOLD":
                    raise PaymentStateError("Chỉ thu cọc được cho đơn đang ở trạng thái giữ chỗ (HOLD).")
                if Payment.objects.filter(booking=booking, payment_type="DEPOSIT", status="SUCCESS").exists():
                    raise PaymentStateError("Đơn đặt tiệc đã có giao dịch đặt cọc thành công.")
                if normalized_amount != booking.deposit_required:
                    raise PaymentAmountError(
                        f"Số tiền cọc phải đúng bằng mức yêu cầu ({booking.deposit_required} VNĐ)."
                    )

                payment, created = cls._insert_payment(
                    booking=booking,
                    manager=manager,
                    payment_type="DEPOSIT",
                    amount=normalized_amount,
                    method=normalized_method,
                    idempotency_key=normalized_key,
                    paid_at=now,
                    original_payment=None,
                    reference=normalized_reference,
                )
                if created:
                    booking.status = "DEPOSITED"
                    booking.save(update_fields=["status", "updated_at"])
                    payment.booking = booking
                return payment, created

        if expired_hold:
            raise PaymentStateError("Đơn giữ chỗ đã hết hạn và đã được hủy.")

    @classmethod
    def settle(cls, manager, booking_id, amount, method, idempotency_key, reference=None):
        """Ghi nhận tất toán đợt cuối cho đơn CONFIRMED và chuyển sang COMPLETED."""
        normalized_amount = cls._normalize_amount(amount, "Số tiền tất toán")
        normalized_method = cls._normalize_method(method)
        normalized_key = cls._normalize_idempotency_key(idempotency_key)
        normalized_reference = cls._normalize_reference(reference)

        replayed = cls._check_replay_before_lock(
            idempotency_key=normalized_key,
            booking_id=booking_id,
            payment_type="FINAL",
            amount=normalized_amount,
            method=normalized_method,
            original_payment_id=None,
            reference=normalized_reference,
        )
        if replayed is not None:
            return replayed, False

        with transaction.atomic():
            booking = get_object_or_404(Booking.objects.select_for_update(), pk=booking_id)
            existing = cls._find_idempotent_payment(
                idempotency_key=normalized_key,
                booking_id=booking.pk,
                payment_type="FINAL",
                amount=normalized_amount,
                method=normalized_method,
                original_payment_id=None,
                reference=normalized_reference,
            )
            if existing is not None:
                return existing, False

            if booking.status != "CONFIRMED":
                raise PaymentStateError("Chỉ tất toán được cho đơn đã xác nhận (CONFIRMED).")
            if Payment.objects.filter(booking=booking, payment_type="FINAL", status="SUCCESS").exists():
                raise PaymentStateError("Đơn đặt tiệc đã có giao dịch tất toán thành công.")

            totals = cls.successful_totals(booking)
            remaining = booking.total_amount - totals["net"]
            if remaining <= 0:
                raise PaymentAmountError("Đơn đặt tiệc không còn số tiền cần tất toán.")
            if normalized_amount != remaining:
                raise PaymentAmountError(
                    f"Số tiền tất toán phải đúng bằng số tiền còn lại ({remaining} VNĐ)."
                )

            now = timezone.now()
            payment, created = cls._insert_payment(
                booking=booking,
                manager=manager,
                payment_type="FINAL",
                amount=normalized_amount,
                method=normalized_method,
                idempotency_key=normalized_key,
                paid_at=now,
                original_payment=None,
                reference=normalized_reference,
            )
            if created:
                booking.status = "COMPLETED"
                booking.save(update_fields=["status", "updated_at"])
                payment.booking = booking
            return payment, created

    @classmethod
    def refund(
        cls,
        manager,
        booking_id,
        original_payment_id,
        amount,
        method,
        idempotency_key,
        reference=None,
    ):
        """Ghi nhận hoàn tiền cho đơn CANCELLED dựa trên quy tắc hoàn cọc trong pricing_snapshot."""
        if type(original_payment_id) is not int or not 1 <= original_payment_id <= cls.MAX_BIGINT:
            raise PaymentError("Mã giao dịch gốc không hợp lệ.")
        normalized_amount = cls._normalize_amount(amount, "Số tiền hoàn")
        normalized_method = cls._normalize_method(method)
        normalized_key = cls._normalize_idempotency_key(idempotency_key)
        normalized_reference = cls._normalize_reference(reference)

        replayed = cls._check_replay_before_lock(
            idempotency_key=normalized_key,
            booking_id=booking_id,
            payment_type="REFUND",
            amount=normalized_amount,
            method=normalized_method,
            original_payment_id=original_payment_id,
            reference=normalized_reference,
        )
        if replayed is not None:
            return replayed, False

        with transaction.atomic():
            booking = get_object_or_404(Booking.objects.select_for_update(), pk=booking_id)
            existing = cls._find_idempotent_payment(
                idempotency_key=normalized_key,
                booking_id=booking.pk,
                payment_type="REFUND",
                amount=normalized_amount,
                method=normalized_method,
                original_payment_id=original_payment_id,
                reference=normalized_reference,
            )
            if existing is not None:
                return existing, False

            if booking.status != "CANCELLED":
                raise PaymentStateError("Chỉ hoàn tiền được cho đơn đặt tiệc đã hủy (CANCELLED).")
            if booking.cancelled_at is None:
                raise PaymentStateError("Đơn đã hủy thiếu thời điểm hủy để đối soát hạn mức hoàn tiền.")

            original_payment = Payment.objects.select_for_update().filter(pk=original_payment_id).first()
            if original_payment is None or original_payment.booking_id != booking.pk:
                raise PaymentError("Giao dịch gốc không tồn tại trong đơn đặt tiệc này.")
            if original_payment.status != "SUCCESS":
                raise PaymentError("Chỉ hoàn tiền được từ giao dịch gốc có trạng thái thành công (SUCCESS).")
            if original_payment.payment_type not in ("DEPOSIT", "FINAL"):
                raise PaymentError("Chỉ hoàn tiền được từ giao dịch thu cọc (DEPOSIT) hoặc tất toán (FINAL).")

            # Đối soát hạn mức còn được phép hoàn từ pricing_snapshot và số tiền còn lại của giao dịch gốc.
            remaining_refundable = cls.refundable_balance(booking, booking.cancelled_at)
            refunded_on_original = Payment.objects.filter(
                original_payment=original_payment,
                payment_type="REFUND",
                status="SUCCESS",
            ).aggregate(total=Sum("amount", default=0))["total"]

            if refunded_on_original + normalized_amount > original_payment.amount:
                raise PaymentAmountError("Tổng số tiền hoàn vượt quá số tiền của giao dịch gốc.")
            if normalized_amount > remaining_refundable:
                raise PaymentAmountError(
                    f"Tổng số tiền hoàn vượt quá hạn mức còn được phép hoàn ({remaining_refundable} VNĐ)."
                )

            now = timezone.now()
            payment, created = cls._insert_payment(
                booking=booking,
                manager=manager,
                payment_type="REFUND",
                amount=normalized_amount,
                method=normalized_method,
                idempotency_key=normalized_key,
                paid_at=now,
                original_payment=original_payment,
                reference=normalized_reference,
            )
            if created:
                payment.booking = booking
            return payment, created
