from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.pricing.exceptions import ActivePolicyNotFoundError
from apps.pricing.models import PricingPolicy, Promotion
from apps.pricing.services.validators import validate_policy_config, validate_promotion_rules

__all__ = [
    "validate_policy_config",
    "validate_promotion_rules",
    "get_active_policy",
    "update_policy",
    "activate_policy",
    "deactivate_promotion",
]


def get_active_policy() -> PricingPolicy:
    """Trả về chính sách giá đang kích hoạt; báo lỗi rõ nếu hệ thống chưa kích hoạt bản nào."""
    policy = PricingPolicy.objects.filter(is_active=True).first()
    if policy is None:
        raise ActivePolicyNotFoundError("Chưa có chính sách giá nào đang được kích hoạt.")
    return policy


@transaction.atomic
def update_policy(pk: int, *, code: str, name: str, config: dict) -> PricingPolicy:
    """Cập nhật chính sách giá trong transaction, khóa bản ghi và chỉ ghi các trường cho phép để bảo toàn is_active."""
    policy = get_object_or_404(PricingPolicy.objects.select_for_update(), pk=pk)
    policy.code = code
    policy.name = name
    policy.config = config
    policy.save(update_fields=["code", "name", "config", "updated_at"])
    return policy


@transaction.atomic
def activate_policy(pk: int) -> PricingPolicy:
    """Kích hoạt một chính sách giá trong transaction: khóa bản ghi, tắt bản cũ trước rồi bật bản mới."""
    # Khóa toàn bộ bản ghi chính sách giá theo thứ tự tăng dần pk để tránh race condition và deadlock.
    list(PricingPolicy.objects.select_for_update().order_by("pk"))
    policy = get_object_or_404(PricingPolicy, pk=pk)

    # Tắt chính sách cũ trước khi bật chính sách mới để luôn thỏa ràng buộc partial unique one_active_policy.
    PricingPolicy.objects.filter(is_active=True).exclude(pk=policy.pk).update(
        is_active=False,
        updated_at=timezone.now(),
    )

    if not policy.is_active:
        policy.is_active = True
        policy.save(update_fields=["is_active", "updated_at"])
    return policy


@transaction.atomic
def deactivate_promotion(pk: int) -> Promotion:
    """Ngừng áp dụng mã khuyến mãi bằng xóa mềm (đặt is_active=False để giữ lịch sử đặt tiệc)."""
    promotion = get_object_or_404(Promotion.objects.select_for_update(), pk=pk)
    if promotion.is_active:
        promotion.is_active = False
        promotion.save(update_fields=["is_active"])
    return promotion
