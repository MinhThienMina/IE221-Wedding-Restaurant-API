from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm
from django.db import transaction
from django.core.exceptions import ValidationError
from .models import User


class AccountChangeForm(UserChangeForm):
    def clean(self):
        data = super().clean()
        if self.instance.pk:
            admins = list(User.objects.filter(
                role=User.Role.SUPER_ADMIN, is_active=True
            ).order_by("pk").values_list("pk", flat=True))
            if admins == [self.instance.pk] and (
                data.get("role") != User.Role.SUPER_ADMIN or not data.get("is_active")
            ):
                raise ValidationError("Cần giữ ít nhất một Super Admin đang hoạt động.")
        return data


@admin.register(User)
class AccountAdmin(UserAdmin):
    form = AccountChangeForm

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if request.method == "POST" and object_id is not None:
            with transaction.atomic():
                # Giữ khóa từ lúc kiểm tra form đến khi lưu, cùng thứ tự với API.
                list(User.objects.select_for_update().filter(
                    role=User.Role.SUPER_ADMIN, is_active=True
                ).order_by("pk").values_list("pk", flat=True))
                return super().changeform_view(request, object_id, form_url, extra_context)
        return super().changeform_view(request, object_id, form_url, extra_context)

    def has_delete_permission(self, request, obj=None):
        # Ngừng tài khoản qua is_active để giữ lịch sử nghiệp vụ.
        return False

    list_display = ("username", "email", "role", "is_active")
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Thông tin", {"fields": ("first_name", "last_name", "email", "phone")}),
        ("Tài khoản", {"fields": ("role", "is_active")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Thông tin", {"fields": ("email", "phone", "role")}),
    )
