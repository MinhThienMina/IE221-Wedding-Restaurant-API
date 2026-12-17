from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.bookings.api.serializers import (
    AvailabilityInput,
    BookingDetailSerializer,
    CancelBookingInput,
    CreateHoldInput,
    QuoteInput,
    UpdateHoldInput,
)
from apps.bookings.engine.availability import AvailabilityEngine
from apps.bookings.models import Booking
from apps.bookings.services.booking import BookingService
from apps.bookings.services.booking_errors import BookingError, SlotConflictError
from apps.pricing.exceptions import PricingError
from apps.users.models import User
from apps.users.permissions import IsCustomer, IsManager


class BookingErrorsMixin:
    def handle_exception(self, exc):
        if isinstance(exc, SlotConflictError):
            exc = ValidationError({"code": exc.code, "detail": str(exc)})
        elif isinstance(exc, (BookingError, PricingError)):
            exc = ValidationError({"detail": str(exc)})
        return super().handle_exception(exc)


class Availability(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        form = AvailabilityInput(data=request.query_params)
        form.is_valid(raise_exception=True)
        return Response(AvailabilityEngine.list_availability(**form.validated_data))


class BookingQuote(BookingErrorsMixin, APIView):
    permission_classes = [IsCustomer]

    def post(self, request):
        form = QuoteInput(data=request.data)
        form.is_valid(raise_exception=True)
        quote = BookingService.quote(**form.validated_data)
        return Response({field: quote[field] for field in (*BookingService.PRICE_FIELDS, "services")})


class BookingCreationMixin(BookingErrorsMixin):
    def post(self, request):
        form = CreateHoldInput(data=request.data)
        form.is_valid(raise_exception=True)
        booking = BookingService.create_hold(request.user, form.validated_data)
        return Response(BookingDetailSerializer(booking).data, status=status.HTTP_201_CREATED)


class BookingDetail(BookingErrorsMixin, APIView):
    permission_classes = [IsCustomer]

    def get(self, request, pk):
        booking = get_object_or_404(Booking, pk=pk, customer=request.user)
        return Response(BookingDetailSerializer(booking).data)

    def put(self, request, pk):
        # Trả 404 cho đơn của người khác kể cả khi payload không hợp lệ.
        get_object_or_404(Booking.objects.only("pk"), pk=pk, customer=request.user)
        form = UpdateHoldInput(data=request.data)
        form.is_valid(raise_exception=True)
        booking = BookingService.update_hold(request.user, pk, form.validated_data)
        return Response(BookingDetailSerializer(booking).data)

    def delete(self, request, pk):
        BookingService.delete_hold(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ConfirmBooking(BookingErrorsMixin, APIView):
    permission_classes = [IsManager]

    def post(self, request, pk):
        booking = BookingService.confirm_booking(pk)
        return Response(BookingDetailSerializer(booking).data)


class CancelBooking(BookingErrorsMixin, APIView):
    permission_classes = [IsCustomer]

    def post(self, request, pk):
        if request.user.role == User.Role.CUSTOMER:
            get_object_or_404(Booking.objects.only("pk"), pk=pk, customer=request.user)
        form = CancelBookingInput(data=request.data)
        form.is_valid(raise_exception=True)
        result = BookingService.cancel_booking(request.user, pk, form.validated_data["reason"])
        return Response(result)


class ManagerCancelBooking(CancelBooking):
    permission_classes = [IsManager]
