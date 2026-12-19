from rest_framework import serializers

from apps.pricing.exceptions import InvalidPricingConfigError
from apps.pricing.models import PricingPolicy, Promotion
from apps.pricing.services.policies import update_policy
from apps.pricing.services.validators import validate_policy_config, validate_promotion_rules


class PromotionCheckInputSerializer(serializers.Serializer):
    """Dữ liệu đầu vào cho API kiểm tra mã khuyến mãi trước khi đặt tiệc."""

    code = serializers.CharField(max_length=30)
    event_date = serializers.DateField()
    subtotal = serializers.IntegerField(min_value=0)
    table_count = serializers.IntegerField(min_value=1)


class PricingPolicySerializer(serializers.ModelSerializer):
    """Serializer quản trị chính sách giá; is_active chỉ thay đổi qua endpoint /activate/."""

    class Meta:
        model = PricingPolicy
        fields = ["id", "code", "name", "config", "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]

    def validate_config(self, value):
        try:
            validate_policy_config(value)
        except InvalidPricingConfigError as exc:
            raise serializers.ValidationError(str(exc)) from exc
        return value

    def update(self, instance, validated_data):
        # Chỉ ghi các trường cho phép sửa qua service layer để không bao giờ ghi đè is_active từ instance cũ.
        return update_policy(
            instance.pk,
            code=validated_data.get("code", instance.code),
            name=validated_data.get("name", instance.name),
            config=validated_data.get("config", instance.config),
        )


class PromotionSerializer(serializers.ModelSerializer):
    """Serializer quản trị mã khuyến mãi (kiểm tra cả khoảng ngày và JSON rules)."""

    class Meta:
        model = Promotion
        fields = ["id", "code", "name", "start_date", "end_date", "rules", "is_active"]
        read_only_fields = ["id"]

    def validate_rules(self, value):
        try:
            validate_promotion_rules(value)
        except InvalidPricingConfigError as exc:
            raise serializers.ValidationError(str(exc)) from exc
        return value

    def validate(self, attrs):
        start_date = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end_date = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start_date and end_date and end_date < start_date:
            raise serializers.ValidationError(
                {"end_date": "Ngày kết thúc phải lớn hơn hoặc bằng ngày bắt đầu."}
            )
        return attrs
