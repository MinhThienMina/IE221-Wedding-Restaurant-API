from django.conf import settings
from django.db import models


class Payment(models.Model):
    booking = models.ForeignKey("bookings.Booking", on_delete=models.PROTECT)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    original_payment = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    payment_type = models.CharField(max_length=10, choices=[(s,s) for s in ("DEPOSIT","FINAL","REFUND")])
    method = models.CharField(max_length=20, choices=[(s,s) for s in ("CASH","BANK_TRANSFER")])
    status = models.CharField(max_length=10, default="PENDING", choices=[(s,s) for s in ("PENDING","SUCCESS","FAILED")])
    amount = models.PositiveBigIntegerField()
    reference = models.CharField(max_length=100, unique=True, null=True, blank=True)
    idempotency_key = models.CharField(max_length=36, unique=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["booking", "status"], name="idx_payment_booking_status")]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(payment_type="REFUND", original_payment__isnull=False)
                           | models.Q(payment_type__in=["DEPOSIT", "FINAL"], original_payment__isnull=True)),
                name="valid_payment_origin",
            ),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="positive_payment"),
            models.CheckConstraint(condition=~models.Q(status="SUCCESS") | models.Q(paid_at__isnull=False), name="successful_payment_dated"),
            models.UniqueConstraint(fields=["booking","payment_type"], condition=models.Q(status="SUCCESS",payment_type__in=["DEPOSIT","FINAL"]), name="single_successful_collection"),
        ]
