from django.db import transaction
from rest_framework.exceptions import ValidationError
from django.shortcuts import get_object_or_404

from apps.users.models import User


def register(**data):
    return User.objects.create_user(**data)


@transaction.atomic
def change_role(pk, role=None, is_active=None):
    # Khóa theo cùng thứ tự để hai quản trị viên không đồng thời hạ quyền nhau.
    admins = list(User.objects.select_for_update().filter(
        role=User.Role.SUPER_ADMIN, is_active=True
    ).order_by("pk").values_list("pk", flat=True))
    user = get_object_or_404(User.objects.select_for_update(), pk=pk)
    role = user.role if role is None else role
    if admins == [user.pk] and (role != User.Role.SUPER_ADMIN or is_active is False):
        raise ValidationError({"role": "Cần giữ ít nhất một Super Admin đang hoạt động."})
    user.role = role
    if is_active is not None:
        user.is_active = is_active
    user.save(update_fields=["role", "is_active"])
    return user
