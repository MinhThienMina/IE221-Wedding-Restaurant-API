from django.urls import path
from .views import BookingList, ManagerBookings, MonthlyCalendar, ExtendHold, Reschedule

from . import booking_views

urlpatterns = [
    path("bookings/", BookingList.as_view()),
    path("manager/bookings/", ManagerBookings.as_view()),
    path("manager/calendar/", MonthlyCalendar.as_view()),
    path("manager/bookings/<int:pk>/extend-hold/", ExtendHold.as_view()),
    path("bookings/<int:pk>/reschedule/", Reschedule.as_view()),
    path("availability/", booking_views.Availability.as_view()),
    path("bookings/quote/", booking_views.BookingQuote.as_view()),
    path("bookings/<int:pk>/", booking_views.BookingDetail.as_view()),
    path("bookings/<int:pk>/cancel/", booking_views.CancelBooking.as_view()),
    path("manager/bookings/<int:pk>/confirm/", booking_views.ConfirmBooking.as_view()),
    path("manager/bookings/<int:pk>/cancel/", booking_views.ManagerCancelBooking.as_view()),
]
