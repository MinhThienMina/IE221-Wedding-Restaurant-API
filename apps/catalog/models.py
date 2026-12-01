from django.core.exceptions import ValidationError
from django.db import models
from .services.catalog import validate_menu, validate_price


class CatalogItem(models.Model):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        abstract = True

    def __str__(self):
        return self.name


class Hall(CatalogItem):
    min_tables = models.IntegerField()
    max_tables = models.IntegerField()

    class Meta:
        db_table = "catalog_hall"
        constraints = [models.CheckConstraint(
            condition=models.Q(min_tables__gte=1, max_tables__gte=models.F("min_tables")),
            name="valid_hall_capacity",
        )]


class MenuPackage(CatalogItem):
    dishes = models.JSONField(default=list, blank=True)
    price_config = models.JSONField()

    class Meta:
        db_table = "catalog_menu_package"

    def clean(self):
        super().clean()
        if not isinstance(self.dishes, list):
            raise ValidationError({"dishes": "Nhập danh sách món ăn."})
        validate_menu(self.price_config)


class ExtraService(CatalogItem):
    class Unit(models.TextChoices):
        PACKAGE = "PACKAGE", "Gói"
        UNIT = "UNIT", "Đơn vị"
        HOUR = "HOUR", "Giờ"

    unit = models.CharField(max_length=20, choices=Unit)
    price_config = models.JSONField()

    class Meta:
        db_table = "catalog_extra_service"

    def clean(self):
        super().clean()
        validate_price(self.price_config, "unit_price")
