"""Các lớp ngoại lệ nghiệp vụ dùng riêng cho module payments."""


class PaymentError(Exception):
    """Ngoại lệ gốc cho toàn bộ lỗi nghiệp vụ thanh toán và hoàn tiền."""


class PaymentStateError(PaymentError):
    """Ngoại lệ khi trạng thái đơn đặt tiệc không cho phép ghi nhận giao dịch."""


class PaymentAmountError(PaymentError):
    """Ngoại lệ khi số tiền thu hoặc hoàn không khớp đối soát."""


class IdempotencyConflictError(PaymentError):
    """Ngoại lệ khi tái sử dụng idempotency_key nhưng khác nội dung giao dịch (HTTP 409)."""

    code = "idempotency_conflict"
