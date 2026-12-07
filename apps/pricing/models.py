from django.core.exceptions import ValidationError
from django.db import models

from apps.pricing.exceptions import InvalidPricingConfigError
from apps.pricing.services.validators import validate_policy_config, validate_promotion_rules


class PricingPolicy(models.Model):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=150)
    config = models.JSONField()
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "pricing_pricing_policy"
        constraints = [
            models.UniqueConstraint(
                fields=["is_active"],
                condition=models.Q(is_active=True),
                name="one_active_policy",
            )
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"

    def clean(self):
        super().clean()
        try:
            validate_policy_config(self.config)
        except InvalidPricingConfigError as exc:
            raise ValidationError({"config": str(exc)}) from exc


class Promotion(models.Model):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=150)
    start_date = models.DateField()
    end_date = models.DateField()
    rules = models.JSONField()
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F("start_date")),
                name="valid_promotion_dates",
            )
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "Ngày kết thúc phải lớn hơn hoặc bằng ngày bắt đầu."})
        try:
            validate_promotion_rules(self.rules)
        except InvalidPricingConfigError as exc:
            raise ValidationError({"rules": str(exc)}) from exc
