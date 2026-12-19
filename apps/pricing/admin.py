from django.contrib import admin, messages

from apps.pricing.models import PricingPolicy, Promotion
from apps.pricing.services.policies import activate_policy, update_policy


@admin.register(PricingPolicy)
class PricingPolicyAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "is_active", "created_at", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("code", "name")
    readonly_fields = ("is_active", "created_at", "updated_at")
    actions = ["activate_selected_policy"]

    @admin.action(description="Kích hoạt chính sách giá đã chọn")
    def activate_selected_policy(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(
                request,
                "Vui lòng chọn đúng 1 chính sách giá để kích hoạt.",
                level=messages.ERROR,
            )
            return
        policy = activate_policy(queryset.first().pk)
        self.message_user(
            request,
            f"Đã kích hoạt chính sách giá {policy.code}.",
            level=messages.SUCCESS,
        )

    def save_model(self, request, obj, form, change):
        if change:
            # Dùng service layer chỉ cập nhật các trường cho phép sửa để bảo toàn is_active khi lưu form cũ.
            updated = update_policy(obj.pk, code=obj.code, name=obj.name, config=obj.config)
            obj.is_active = updated.is_active
            obj.updated_at = updated.updated_at
            return
        obj.is_active = False
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        # Không cho xóa cứng chính sách giá để bảo toàn lịch sử đơn đặt tiệc.
        return False


@admin.register(Promotion)
class PromotionAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "start_date", "end_date", "is_active")
    list_filter = ("is_active",)
    search_fields = ("code", "name")

    def has_delete_permission(self, request, obj=None):
        # Ngừng khuyến mãi bằng cách bỏ chọn is_active thay vì xóa cứng.
        return False
