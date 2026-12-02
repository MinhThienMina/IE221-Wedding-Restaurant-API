from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("api/v1/", include("apps.pricing.api.urls")),
    path("api/v1/", include("apps.bookings.api.urls")),
    path("api/v1/", include("apps.payments.api.urls")),
    path("admin/", admin.site.urls),
    path("api/v1/", include("apps.users.api.urls")),
    path("api/v1/", include("apps.catalog.api.urls")),
]
