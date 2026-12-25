from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.pricing.engine.pricing import PricingEngine
from apps.pricing.exceptions import ActivePolicyNotFoundError
from apps.pricing.models import PricingPolicy, Promotion
from apps.pricing.services.policies import activate_policy, deactivate_promotion, get_active_policy
from apps.users.permissions import IsSuperAdmin

from .serializers import (
    PricingPolicySerializer,
    PromotionCheckInputSerializer,
    PromotionSerializer,
)


class ActivePolicy(APIView):
    """Xem chính sách giá hiện hành (yêu cầu đã đăng nhập JWT)."""

    @extend_schema(
        tags=["Chính sách giá & Khuyến mãi"],
        summary="Xem chính sách giá đang áp dụng",
        responses={
            200: inline_serializer(
                name="ActivePolicyResponse",
                fields={
                    "code": serializers.CharField(),
                    "name": serializers.CharField(),
                    "config": serializers.JSONField(),
                },
            )
        },
    )
    def get(self, request):
        try:
            policy = get_active_policy()
        except ActivePolicyNotFoundError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        return Response({"code": policy.code, "name": policy.name, "config": policy.config})


class CheckPromotion(APIView):
    """Kiểm tra tính hợp lệ và số tiền giảm dự kiến của mã khuyến mãi."""

    @extend_schema(
        tags=["Chính sách giá & Khuyến mãi"],
        summary="Kiểm tra hợp lệ và mức giảm của mã khuyến mãi",
        request=PromotionCheckInputSerializer,
        responses={
            200: inline_serializer(
                name="PromotionCheckResponse",
                fields={
                    "valid": serializers.BooleanField(),
                    "discount_amount": serializers.IntegerField(),
                },
            )
        },
    )
    def post(self, request):
        serializer = PromotionCheckInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        promo = Promotion.objects.filter(code=data["code"], is_active=True).first()
        discount = None
        if promo:
            discount = PricingEngine.promotion_discount(
                promo.rules,
                promo.start_date,
                promo.end_date,
                data["event_date"],
                data["subtotal"],
                data["table_count"],
            )
        return Response({"valid": discount is not None, "discount_amount": discount or 0})


class PricingPolicyListCreateView(APIView):
    """Super Admin xem danh sách và tạo mới chính sách giá (mặc định is_active=False)."""

    permission_classes = [IsSuperAdmin]

    @extend_schema(
        tags=["Chính sách giá & Khuyến mãi"],
        summary="Danh sách chính sách giá (Super Admin)",
        operation_id="admin_pricing_policies_list",
        responses={200: PricingPolicySerializer(many=True)},
    )
    def get(self, request):
        policies = PricingPolicy.objects.order_by("id")
        serializer = PricingPolicySerializer(policies, many=True)
        return Response(serializer.data)

    @extend_schema(
        tags=["Chính sách giá & Khuyến mãi"],
        summary="Tạo chính sách giá mới (Super Admin)",
        request=PricingPolicySerializer,
        responses={201: PricingPolicySerializer},
    )
    def post(self, request):
        serializer = PricingPolicySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        policy = serializer.save(is_active=False)
        return Response(PricingPolicySerializer(policy).data, status=status.HTTP_201_CREATED)


class PricingPolicyDetailView(APIView):
    """Super Admin xem chi tiết hoặc cập nhật toàn phần (PUT) một chính sách giá."""

    permission_classes = [IsSuperAdmin]

    @extend_schema(
        tags=["Chính sách giá & Khuyến mãi"],
        summary="Chi tiết chính sách giá (Super Admin)",
        operation_id="admin_pricing_policies_retrieve",
        responses={200: PricingPolicySerializer},
    )
    def get(self, request, pk):
        policy = get_object_or_404(PricingPolicy, pk=pk)
        return Response(PricingPolicySerializer(policy).data)

    @extend_schema(
        tags=["Chính sách giá & Khuyến mãi"],
        summary="Cập nhật chính sách giá (Super Admin)",
        request=PricingPolicySerializer,
        responses={200: PricingPolicySerializer},
    )
    def put(self, request, pk):
        # Bọc toàn bộ đọc-kiểm tra-lưu trong transaction kèm khóa bản ghi để tránh race condition với /activate/.
        with transaction.atomic():
            policy = get_object_or_404(PricingPolicy.objects.select_for_update(), pk=pk)
            serializer = PricingPolicySerializer(policy, data=request.data)
            serializer.is_valid(raise_exception=True)
            updated_policy = serializer.save()
        return Response(PricingPolicySerializer(updated_policy).data)


class PricingPolicyActivateView(APIView):
    """Super Admin kích hoạt một chính sách giá và tự động tắt bản cũ."""

    permission_classes = [IsSuperAdmin]

    @extend_schema(
        tags=["Chính sách giá & Khuyến mãi"],
        summary="Kích hoạt chính sách giá (Super Admin)",
        request=None,
        responses={200: PricingPolicySerializer},
    )
    def post(self, request, pk):
        policy = activate_policy(pk)
        return Response(PricingPolicySerializer(policy).data, status=status.HTTP_200_OK)


class PromotionListCreateView(APIView):
    """Super Admin xem danh sách và tạo mới mã khuyến mãi."""

    permission_classes = [IsSuperAdmin]

    @extend_schema(
        tags=["Chính sách giá & Khuyến mãi"],
        summary="Danh sách mã khuyến mãi (Super Admin)",
        operation_id="admin_promotions_list",
        responses={200: PromotionSerializer(many=True)},
    )
    def get(self, request):
        promotions = Promotion.objects.order_by("id")
        serializer = PromotionSerializer(promotions, many=True)
        return Response(serializer.data)

    @extend_schema(
        tags=["Chính sách giá & Khuyến mãi"],
        summary="Tạo mã khuyến mãi mới (Super Admin)",
        request=PromotionSerializer,
        responses={201: PromotionSerializer},
    )
    def post(self, request):
        serializer = PromotionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        promotion = serializer.save()
        return Response(PromotionSerializer(promotion).data, status=status.HTTP_201_CREATED)


class PromotionDetailView(APIView):
    """Super Admin xem, cập nhật (PUT) hoặc ngừng áp dụng (DELETE xóa mềm) mã khuyến mãi."""

    permission_classes = [IsSuperAdmin]

    @extend_schema(
        tags=["Chính sách giá & Khuyến mãi"],
        summary="Chi tiết mã khuyến mãi (Super Admin)",
        operation_id="admin_promotions_retrieve",
        responses={200: PromotionSerializer},
    )
    def get(self, request, pk):
        promotion = get_object_or_404(Promotion, pk=pk)
        return Response(PromotionSerializer(promotion).data)

    @extend_schema(
        tags=["Chính sách giá & Khuyến mãi"],
        summary="Cập nhật mã khuyến mãi (Super Admin)",
        request=PromotionSerializer,
        responses={200: PromotionSerializer},
    )
    def put(self, request, pk):
        promotion = get_object_or_404(Promotion, pk=pk)
        serializer = PromotionSerializer(promotion, data=request.data)
        serializer.is_valid(raise_exception=True)
        updated_promotion = serializer.save()
        return Response(PromotionSerializer(updated_promotion).data)

    @extend_schema(
        tags=["Chính sách giá & Khuyến mãi"],
        summary="Ngừng áp dụng / xóa mềm mã khuyến mãi (Super Admin)",
        responses={204: None},
    )
    def delete(self, request, pk):
        deactivate_promotion(pk)
        return Response(status=status.HTTP_204_NO_CONTENT)
