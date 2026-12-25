from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/v1/", include("apps.pricing.api.urls")),
    path("api/v1/", include("apps.bookings.api.urls")),
    path("api/v1/", include("apps.payments.api.urls")),
    path("admin/", admin.site.urls),
    path("api/v1/", include("apps.users.api.urls")),
    path("api/v1/", include("apps.catalog.api.urls")),
]
