from django.conf import settings
from django.db import models


class Booking(models.Model):
    STATES = ["HOLD", "DEPOSITED", "CONFIRMED", "COMPLETED", "CANCELLED"]
    code = models.CharField(max_length=30, unique=True)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    hall = models.ForeignKey("catalog.Hall", on_delete=models.PROTECT)
    menu_package = models.ForeignKey("catalog.MenuPackage", on_delete=models.PROTECT)
    pricing_policy = models.ForeignKey("pricing.PricingPolicy", on_delete=models.PROTECT)
    promotion = models.ForeignKey("pricing.Promotion", null=True, blank=True, on_delete=models.PROTECT)
    event_date = models.DateField()
    shift = models.CharField(max_length=10, choices=[("LUNCH","Trưa"), ("DINNER","Tối")])
    table_count = models.PositiveIntegerField()
    contact_name = models.CharField(max_length=150)
    contact_phone = models.CharField(max_length=20)
    status = models.CharField(max_length=15, default="HOLD", choices=[(s,s) for s in STATES])
    hold_expires_at = models.DateTimeField()
    menu_unit_price = models.PositiveBigIntegerField()
    menu_subtotal = models.PositiveBigIntegerField()
    service_subtotal = models.PositiveBigIntegerField(default=0)
    surcharge_amount = models.PositiveBigIntegerField(default=0)
    discount_amount = models.PositiveBigIntegerField(default=0)
    total_amount = models.PositiveBigIntegerField()
    deposit_required = models.PositiveBigIntegerField()
    pricing_snapshot = models.JSONField()
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["hall", "event_date", "shift"], name="idx_booking_slot"),
            models.Index(fields=["customer", "created_at"], name="idx_booking_customer"),
            models.Index(fields=["status", "hold_expires_at"], name="idx_booking_expiry"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["hall", "event_date", "shift"], condition=~models.Q(status="CANCELLED"), name="uq_booking_active_slot"),
            models.CheckConstraint(condition=models.Q(table_count__gt=0), name="positive_table_count"),
            models.CheckConstraint(condition=models.Q(deposit_required__gt=0, deposit_required__lte=models.F("total_amount")), name="valid_booking_deposit"),
            models.CheckConstraint(condition=models.Q(total_amount=models.F("menu_subtotal") + models.F("service_subtotal") + models.F("surcharge_amount") - models.F("discount_amount")), name="balanced_booking_total"),
        ]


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
        constraints = [
            models.UniqueConstraint(fields=["booking","service"], name="uq_booking_service"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="positive_service_quantity"),
            models.CheckConstraint(condition=models.Q(line_total=models.F("quantity") * models.F("unit_price")), name="balanced_service_line"),
        ]
