from django.db.models import Sum, Q
from django.db.models.functions import TruncDate, TruncMonth
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.bookings.models import Booking
from apps.payments.models import Payment
from apps.users.permissions import IsManager


def transactions(user, pk):
    qs = Booking.objects.all()
    if user.role == "CUSTOMER":
        qs = qs.filter(customer=user)
    return Payment.objects.filter(booking=get_object_or_404(qs,pk=pk))


def totals():
    return dict(collected=Sum("amount",filter=Q(payment_type__in=["DEPOSIT","FINAL"]),default=0),
                refunded=Sum("amount",filter=Q(payment_type="REFUND"),default=0))


class PaymentList(APIView):
    def get(self, request, pk):
        qs = transactions(request.user,pk)
        for key in ["payment_type","status"]:
            if key in request.query_params:
                value = serializers.ChoiceField(Payment._meta.get_field(key).choices).run_validation(request.query_params[key])
                qs = qs.filter(**{key:value})
        return Response(list(qs.order_by("pk").values("id","payment_type","status","amount","method","paid_at")))


class Summary(APIView):
    def get(self, request, pk):
        qs = transactions(request.user,pk)
        booking = Booking.objects.get(pk=pk)
        result = qs.filter(status="SUCCESS").aggregate(**totals())
        net = result["collected"] - result["refunded"]
        return Response(dict(**result,net=net,remaining=0 if booking.status=="CANCELLED" else max(0,booking.total_amount-net)))


class Revenue(APIView):
    permission_classes = [IsManager]

    def get(self, request):
        params = request.query_params
        period = serializers.ChoiceField(["day","month"]).run_validation(params.get("period","day"))
        qs = Payment.objects.filter(status="SUCCESS")
        for key, lookup in [("start","paid_at__date__gte"),("end","paid_at__date__lte")]:
            if key in params:
                qs = qs.filter(**{lookup:serializers.DateField().run_validation(params[key])})
        bucket = TruncDate("paid_at") if period=="day" else TruncMonth("paid_at")
        rows = qs.annotate(bucket=bucket).values("bucket").annotate(**totals()).order_by("bucket")
        return Response([dict(period=r["bucket"].strftime("%Y-%m-%d" if period=="day" else "%Y-%m"),
                              collected=r["collected"],refunded=r["refunded"],net=r["collected"]-r["refunded"]) for r in rows])
