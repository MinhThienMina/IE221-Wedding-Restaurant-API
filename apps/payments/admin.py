from django.contrib import admin

from apps.payments.models import Payment
from apps.users.models import User


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    """Quản trị lịch sử thanh toán trên Django Admin: chỉ đọc với giao dịch SUCCESS, tắt sửa số tiền và tắt xóa."""

    list_display = (
        "id",
        "booking",
        "payment_type",
        "method",
        "status",
        "amount",
        "paid_at",
        "recorded_by",
    )
    list_filter = ("payment_type", "status", "method", "paid_at")
    search_fields = ("booking__code", "reference", "idempotency_key")
    list_select_related = ("booking", "recorded_by", "original_payment")
    readonly_fields = (
        "booking",
        "recorded_by",
        "original_payment",
        "payment_type",
        "status",
        "amount",
        "idempotency_key",
        "paid_at",
        "created_at",
    )

    @staticmethod
    def _is_active_manager(user):
        return (
            user.is_authenticated
            and user.is_active
            and user.is_staff
            and getattr(user, "role", None) == User.Role.MANAGER
        )

    def has_module_permission(self, request):
        return self._is_active_manager(request.user) or super().has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        return self._is_active_manager(request.user) or super().has_view_permission(request, obj)

    def has_add_permission(self, request):
        # Mọi giao dịch phải tạo qua PaymentService để đảm bảo transaction, idempotency và đồng bộ Booking.
        return False

    def has_change_permission(self, request, obj=None):
        # Giao dịch đã thành công (SUCCESS) chỉ đọc hoàn toàn để bảo toàn đối soát kế toán.
        if obj is not None and obj.status == "SUCCESS":
            return False
        return self._is_active_manager(request.user) or super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        # Không cho xóa giao dịch thanh toán để bảo toàn lịch sử đối soát kế toán.
        return False
