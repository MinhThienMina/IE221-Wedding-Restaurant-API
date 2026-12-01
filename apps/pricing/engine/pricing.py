from decimal import Decimal, ROUND_HALF_UP


def money(value):
    return int(Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def menu_price(config, tables):
    tiers = [t for t in config["tiers"] if t["min_tables"] <= tables]
    if tiers:
        return max(tiers, key=lambda t: t["min_tables"])["price_per_table"]
    return config["base_price_per_table"]


def promotion_discount(rules, start, end, date, subtotal, tables):
    if not start <= date <= end or tables < rules.get("min_tables", 0) or subtotal < rules.get("min_subtotal", 0):
        return None
    value = Decimal(str(rules["value"]))
    if rules["discount_type"] == "PERCENT":
        value *= subtotal
    elif rules["discount_type"] != "FIXED":
        raise ValueError("Loại khuyến mãi không hợp lệ")
    return min(subtotal, money(value), rules.get("max_discount", subtotal))
