from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User


@admin.register(User)
class AccountAdmin(UserAdmin):
    list_display = ("username", "email", "role", "is_active")
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Thông tin", {"fields": ("first_name", "last_name", "email", "phone")}),
        ("Tài khoản", {"fields": ("role", "is_active")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Thông tin", {"fields": ("email", "phone", "role")}),
    )
