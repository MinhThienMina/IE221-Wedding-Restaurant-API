from django.urls import path

from .views import (
    ActivePolicy,
    CheckPromotion,
    PricingPolicyActivateView,
    PricingPolicyDetailView,
    PricingPolicyListCreateView,
    PromotionDetailView,
    PromotionListCreateView,
)

urlpatterns = [
    path("pricing/policies/active/", ActivePolicy.as_view()),
    path("pricing/promotions/check/", CheckPromotion.as_view()),
    path("admin/pricing-policies/", PricingPolicyListCreateView.as_view()),
    path("admin/pricing-policies/<int:pk>/", PricingPolicyDetailView.as_view()),
    path("admin/pricing-policies/<int:pk>/activate/", PricingPolicyActivateView.as_view()),
    path("admin/promotions/", PromotionListCreateView.as_view()),
    path("admin/promotions/<int:pk>/", PromotionDetailView.as_view()),
]
