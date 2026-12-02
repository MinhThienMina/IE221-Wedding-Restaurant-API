from django.core.exceptions import ValidationError


def active_items(model):
    return model.objects.filter(is_active=True).order_by("pk")


def validate_price(config, key):
    value = config.get(key) if isinstance(config, dict) else None
    if type(value) is not int or value < 0:
        raise ValidationError({"price_config": f"{key} phải là số nguyên không âm."})


def validate_menu(config):
    validate_price(config, "base_price_per_table")
    if not isinstance(config.get("tiers"), list):
        raise ValidationError({"price_config": "tiers phải là danh sách."})
    thresholds = set()
    for tier in config["tiers"]:
        validate_price(tier, "price_per_table")
        validate_price(tier, "min_tables")
        minimum = tier["min_tables"]
        if minimum < 1 or minimum in thresholds:
            raise ValidationError({"price_config": "Ngưỡng số bàn phải từ 1 và không được trùng."})
        thresholds.add(minimum)
