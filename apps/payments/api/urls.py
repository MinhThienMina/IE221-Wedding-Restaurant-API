from django.urls import path
from .views import PaymentList, Summary, Revenue

urlpatterns = [
    path("bookings/<int:pk>/payments/", PaymentList.as_view()),
    path("bookings/<int:pk>/payments/summary/", Summary.as_view()),
    path("manager/revenue/", Revenue.as_view()),
]
