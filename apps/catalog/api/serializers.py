from rest_framework import serializers
from apps.catalog.models import ExtraService, Hall, MenuPackage


class HallSerializer(serializers.ModelSerializer):
    class Meta:
        model = Hall
        fields = ["id", "code", "name", "description", "min_tables", "max_tables"]


class MenuPackageSerializer(serializers.ModelSerializer):
    class Meta:
        model = MenuPackage
        fields = ["id", "code", "name", "description", "dishes", "price_config"]


class ExtraServiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExtraService
        fields = ["id", "code", "name", "description", "unit", "price_config"]
