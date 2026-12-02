from django.urls import path
from .views import ActivePolicy, CheckPromotion

urlpatterns = [
    path("pricing/policies/active/", ActivePolicy.as_view()),
    path("pricing/promotions/check/", CheckPromotion.as_view()),
]
