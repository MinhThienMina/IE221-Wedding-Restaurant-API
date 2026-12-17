class BookingError(Exception):
    """Lỗi nghiệp vụ trả về cho khách hàng đặt tiệc."""


class BookingStateError(BookingError):
    """Trạng thái đơn không cho phép thao tác."""


class SlotConflictError(BookingError):
    code = "slot_conflict"

    def __init__(self):
        super().__init__("Sảnh đã có tiệc trong ca này.")
