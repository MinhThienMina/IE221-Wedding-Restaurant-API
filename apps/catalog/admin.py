from django.contrib import admin
from .models import ExtraService, Hall, MenuPackage


@admin.register(Hall, MenuPackage, ExtraService)
class CatalogAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "is_active")
    list_filter = ("is_active",)
    search_fields = ("code", "name")

    def has_delete_permission(self, request, obj=None):
        return False
