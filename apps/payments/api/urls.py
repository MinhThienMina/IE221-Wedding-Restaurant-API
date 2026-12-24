from django.urls import path

from .views import (
    PaymentList,
    RecordDepositView,
    RefundPaymentView,
    Revenue,
    SettleBookingView,
    Summary,
)

urlpatterns = [
    path("bookings/<int:pk>/payments/", PaymentList.as_view()),
    path("bookings/<int:pk>/payments/summary/", Summary.as_view()),
    path("manager/revenue/", Revenue.as_view()),
    path("manager/bookings/<int:pk>/deposit/", RecordDepositView.as_view()),
    path("manager/bookings/<int:pk>/settle/", SettleBookingView.as_view()),
    path("manager/bookings/<int:pk>/refund/", RefundPaymentView.as_view()),
]
