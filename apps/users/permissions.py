from rest_framework.permissions import BasePermission
from .models import User


class IsCustomer(BasePermission):
    def has_permission(self, request, view):
        return getattr(request.user, "role", None) == User.Role.CUSTOMER


class IsManager(BasePermission):
    def has_permission(self, request, view):
        return getattr(request.user, "role", None) in (User.Role.MANAGER, User.Role.SUPER_ADMIN)


class IsSuperAdmin(BasePermission):
    def has_permission(self, request, view):
        return getattr(request.user, "role", None) == User.Role.SUPER_ADMIN
