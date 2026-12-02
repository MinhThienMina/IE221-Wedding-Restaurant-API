from decimal import Decimal, ROUND_HALF_UP


def money(value):
    return int(Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def menu_price(config, tables):
    tiers = [t for t in config["tiers"] if t["min_tables"] <= tables]
    if tiers:
        return max(tiers, key=lambda t: t["min_tables"])["price_per_table"]
    return config["base_price_per_table"]


def promotion_discount(rules, start, end, date, subtotal, tables):
    min_tables = rules.get("min_tables") or 0
    min_subtotal = rules.get("min_subtotal") or 0
    if not start <= date <= end or tables < min_tables or subtotal < min_subtotal:
        return None
    value = Decimal(str(rules["value"]))
    if rules["discount_type"] == "PERCENT":
        value *= subtotal
    elif rules["discount_type"] != "FIXED":
        raise ValueError("Loại khuyến mãi không hợp lệ")
    cap = rules.get("max_discount")
    return min(subtotal, money(value), subtotal if cap is None else cap)
