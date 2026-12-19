"""Các lớp ngoại lệ nghiệp vụ dùng riêng cho module bookings."""


class BookingError(Exception):
    """Ngoại lệ gốc cho toàn bộ lỗi nghiệp vụ trong module đặt tiệc."""


class InvalidRecommendationInputError(BookingError, ValueError):
    """Ngoại lệ khi tham số đầu vào cho chức năng gợi ý gói tiệc không hợp lệ."""


class BookingStateError(BookingError):
    """Trạng thái đơn không cho phép thao tác."""


class SlotConflictError(BookingError):
    code = "slot_conflict"

    def __init__(self):
        super().__init__("Sảnh đã có tiệc trong ca này.")
