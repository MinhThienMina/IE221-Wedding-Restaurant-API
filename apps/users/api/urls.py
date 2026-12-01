from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from .views import AccountList, AccountRoleView, RegisterView

urlpatterns = [
    path("auth/register/", RegisterView.as_view()),
    path("auth/token/", TokenObtainPairView.as_view()),
    path("auth/token/refresh/", TokenRefreshView.as_view()),
    path("admin/users/", AccountList.as_view()),
    path("admin/users/<int:pk>/", AccountRoleView.as_view()),
]
