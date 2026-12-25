from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema, inline_serializer
from rest_framework import serializers, status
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
from apps.bookings.exceptions import BookingError, SlotConflictError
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

    @extend_schema(
        tags=["Đặt tiệc"],
        summary="Kiểm tra tình trạng trống của các sảnh theo ngày và ca",
        parameters=[
            OpenApiParameter(
                name="event_date",
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
                required=True,
                description="Ngày tổ chức tiệc (YYYY-MM-DD).",
            ),
            OpenApiParameter(
                name="shift",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=True,
                enum=["LUNCH", "DINNER"],
                description="Ca tổ chức tiệc (LUNCH hoặc DINNER).",
            ),
        ],
        responses={
            200: inline_serializer(
                name="HallAvailabilityItem",
                fields={
                    "hall_id": serializers.IntegerField(),
                    "available": serializers.BooleanField(),
                },
                many=True,
            )
        },
    )
    def get(self, request):
        form = AvailabilityInput(data=request.query_params)
        form.is_valid(raise_exception=True)
        return Response(AvailabilityEngine.list_availability(**form.validated_data))


class BookingQuote(BookingErrorsMixin, APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=["Đặt tiệc"],
        summary="Báo giá đặt tiệc chi tiết (chưa tạo đơn)",
        request=QuoteInput,
        responses={
            200: inline_serializer(
                name="BookingQuoteResponse",
                fields={
                    "menu_unit_price": serializers.IntegerField(),
                    "menu_subtotal": serializers.IntegerField(),
                    "service_subtotal": serializers.IntegerField(),
                    "surcharge_amount": serializers.IntegerField(),
                    "discount_amount": serializers.IntegerField(),
                    "total_amount": serializers.IntegerField(),
                    "deposit_required": serializers.IntegerField(),
                    "services": serializers.ListField(child=serializers.JSONField()),
                },
            )
        },
    )
    def post(self, request):
        form = QuoteInput(data=request.data)
        form.is_valid(raise_exception=True)
        quote = BookingService.quote(**form.validated_data)
        return Response({field: quote[field] for field in (*BookingService.PRICE_FIELDS, "services")})


class BookingCreationMixin(BookingErrorsMixin):
    @extend_schema(
        tags=["Đặt tiệc"],
        summary="Tạo đơn giữ chỗ HOLD",
        request=CreateHoldInput,
        responses={201: BookingDetailSerializer},
    )
    def post(self, request):
        form = CreateHoldInput(data=request.data)
        form.is_valid(raise_exception=True)
        booking = BookingService.create_hold(request.user, form.validated_data)
        return Response(BookingDetailSerializer(booking).data, status=status.HTTP_201_CREATED)


class BookingDetail(BookingErrorsMixin, APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=["Đặt tiệc"],
        summary="Xem chi tiết đơn đặt tiệc của khách hàng",
        responses={200: BookingDetailSerializer},
    )
    def get(self, request, pk):
        booking = get_object_or_404(Booking, pk=pk, customer=request.user)
        return Response(BookingDetailSerializer(booking).data)

    @extend_schema(
        tags=["Đặt tiệc"],
        summary="Cập nhật đơn giữ chỗ HOLD",
        request=UpdateHoldInput,
        responses={200: BookingDetailSerializer},
    )
    def put(self, request, pk):
        # Trả 404 cho đơn của người khác kể cả khi payload không hợp lệ.
        get_object_or_404(Booking.objects.only("pk"), pk=pk, customer=request.user)
        form = UpdateHoldInput(data=request.data)
        form.is_valid(raise_exception=True)
        booking = BookingService.update_hold(request.user, pk, form.validated_data)
        return Response(BookingDetailSerializer(booking).data)

    @extend_schema(
        tags=["Đặt tiệc"],
        summary="Xóa mềm / hủy nhanh đơn giữ chỗ HOLD",
        responses={204: None},
    )
    def delete(self, request, pk):
        BookingService.delete_hold(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ConfirmBooking(BookingErrorsMixin, APIView):
    permission_classes = [IsManager]

    @extend_schema(
        tags=["Quản lý đặt tiệc"],
        summary="Xác nhận đơn đã đặt cọc (DEPOSITED -> CONFIRMED)",
        request=None,
        responses={200: BookingDetailSerializer},
    )
    def post(self, request, pk):
        booking = BookingService.confirm_booking(pk)
        return Response(BookingDetailSerializer(booking).data)


class CancelBooking(BookingErrorsMixin, APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=["Đặt tiệc"],
        summary="Khách hàng hủy đơn đặt tiệc và tính số tiền được hoàn",
        request=CancelBookingInput,
        responses={
            200: inline_serializer(
                name="CancelBookingResponse",
                fields={
                    "status": serializers.CharField(),
                    "refundable_amount": serializers.IntegerField(),
                },
            )
        },
    )
    def post(self, request, pk):
        if request.user.role == User.Role.CUSTOMER:
            get_object_or_404(Booking.objects.only("pk"), pk=pk, customer=request.user)
        form = CancelBookingInput(data=request.data)
        form.is_valid(raise_exception=True)
        result = BookingService.cancel_booking(request.user, pk, form.validated_data["reason"])
        return Response(result)


class ManagerCancelBooking(CancelBooking):
    permission_classes = [IsManager]

    @extend_schema(
        tags=["Quản lý đặt tiệc"],
        summary="Quản lý hủy đơn đặt tiệc và tính số tiền được hoàn",
        request=CancelBookingInput,
        responses={
            200: inline_serializer(
                name="ManagerCancelBookingResponse",
                fields={
                    "status": serializers.CharField(),
                    "refundable_amount": serializers.IntegerField(),
                },
            )
        },
    )
    def post(self, request, pk):
        return super().post(request, pk)
