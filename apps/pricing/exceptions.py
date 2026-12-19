"""Các lớp ngoại lệ nghiệp vụ dùng riêng cho module pricing."""


class PricingError(Exception):
    """Ngoại lệ gốc cho toàn bộ lỗi nghiệp vụ liên quan đến chính sách giá."""


class InvalidPricingConfigError(PricingError, ValueError):
    """Ngoại lệ khi cấu hình JSON chính sách giá, khuyến mãi hoặc dữ liệu tính giá không hợp lệ."""


class ActivePolicyNotFoundError(PricingError):
    """Ngoại lệ khi hệ thống chưa có chính sách giá nào đang được kích hoạt."""
