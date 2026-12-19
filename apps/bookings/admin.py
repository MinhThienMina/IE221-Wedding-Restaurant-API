from django.contrib import admin

from apps.bookings.models import Booking, BookingServiceLine
from apps.users.models import User


class BookingReadOnlyAdmin(admin.ModelAdmin):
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
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Booking)
class BookingAdmin(BookingReadOnlyAdmin):
    list_display = ("code", "customer", "hall", "event_date", "shift", "status", "total_amount")
    list_filter = ("status", "shift", "hall", "event_date")
    search_fields = ("code", "contact_name", "contact_phone")
    list_select_related = ("customer", "hall")


@admin.register(BookingServiceLine)
class BookingServiceLineAdmin(BookingReadOnlyAdmin):
    list_display = ("booking", "service_name_snapshot", "quantity", "unit_price", "line_total")
    list_select_related = ("booking",)
    search_fields = ("booking__code", "service_name_snapshot")
