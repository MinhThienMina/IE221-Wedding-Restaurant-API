from django.urls import path
from .views import (
    BookingList,
    BookingRecommendationView,
    ExtendHold,
    ManagerBookings,
    MonthlyCalendar,
    Reschedule,
)

urlpatterns = [
    path("bookings/recommend/", BookingRecommendationView.as_view()),
    path("bookings/", BookingList.as_view()),
    path("manager/bookings/", ManagerBookings.as_view()),
    path("manager/calendar/", MonthlyCalendar.as_view()),
    path("manager/bookings/<int:pk>/extend-hold/", ExtendHold.as_view()),
    path("bookings/<int:pk>/reschedule/", Reschedule.as_view()),
]
