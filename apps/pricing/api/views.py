from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.pricing.models import PricingPolicy, Promotion
from apps.pricing.engine.pricing import promotion_discount


class ActivePolicy(APIView):
    def get(self, request):
        policy = get_object_or_404(PricingPolicy, is_active=True)
        return Response({"code": policy.code, "name": policy.name, "config": policy.config})


class PromoInput(serializers.Serializer):
    code = serializers.CharField(max_length=30)
    event_date = serializers.DateField()
    subtotal = serializers.IntegerField(min_value=0)
    table_count = serializers.IntegerField(min_value=1)


class CheckPromotion(APIView):
    def post(self, request):
        form = PromoInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        promo = Promotion.objects.filter(code=data["code"], is_active=True).first()
        discount = None
        if promo:
            discount = promotion_discount(promo.rules, promo.start_date, promo.end_date, data["event_date"], data["subtotal"], data["table_count"])
        return Response({"valid": discount is not None, "discount_amount": discount or 0})
