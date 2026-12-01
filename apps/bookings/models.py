from django.conf import settings
from django.db import models


class Booking(models.Model):
    STATES = ["HOLD", "DEPOSITED", "CONFIRMED", "COMPLETED", "CANCELLED"]
    code = models.CharField(max_length=30, unique=True)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    hall = models.ForeignKey("catalog.Hall", on_delete=models.PROTECT)
    menu_package = models.ForeignKey("catalog.MenuPackage", on_delete=models.PROTECT)
    pricing_policy = models.ForeignKey("pricing.PricingPolicy", on_delete=models.PROTECT)
    promotion = models.ForeignKey("pricing.Promotion", null=True, on_delete=models.PROTECT)
    event_date = models.DateField()
    shift = models.CharField(max_length=10, choices=[("LUNCH","Trưa"), ("DINNER","Tối")])
    table_count = models.PositiveIntegerField()
    contact_name = models.CharField(max_length=150)
    contact_phone = models.CharField(max_length=20)
    status = models.CharField(max_length=15, default="HOLD", choices=[(s,s) for s in STATES])
    hold_expires_at = models.DateTimeField()
    menu_unit_price = models.PositiveBigIntegerField()
    menu_subtotal = models.PositiveBigIntegerField()
    service_subtotal = models.PositiveBigIntegerField()
    surcharge_amount = models.PositiveBigIntegerField()
    discount_amount = models.PositiveBigIntegerField()
    total_amount = models.PositiveBigIntegerField()
    deposit_required = models.PositiveBigIntegerField()
    pricing_snapshot = models.JSONField()
    cancelled_at = models.DateTimeField(null=True)
    cancellation_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["hall","event_date","shift"], condition=~models.Q(status="CANCELLED"), name="uq_booking_active_slot")]


class BookingServiceLine(models.Model):
    booking = models.ForeignKey(Booking, on_delete=models.PROTECT)
    service = models.ForeignKey("catalog.ExtraService", on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    service_name_snapshot = models.CharField(max_length=150)
    service_unit_snapshot = models.CharField(max_length=20)
    unit_price = models.PositiveBigIntegerField()
    line_total = models.PositiveBigIntegerField()

    class Meta:
        db_table = "bookings_booking_service"
        constraints = [models.UniqueConstraint(fields=["booking","service"], name="uq_booking_service")]
