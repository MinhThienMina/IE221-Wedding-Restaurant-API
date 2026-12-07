from datetime import date
from decimal import Decimal, InvalidOperation

from apps.pricing.exceptions import InvalidPricingConfigError

REQUIRED_SHIFTS = ("LUNCH", "DINNER")


def _parse_rate(value, field_name: str, allow_zero: bool = True) -> Decimal:
    """Kiểm tra một tỷ lệ phần trăm dạng số hoặc chuỗi số nằm trong [0, 1] (hoặc (0, 1])."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise InvalidPricingConfigError(f"{field_name} phải là số hoặc chuỗi số hợp lệ.")
    if isinstance(value, str) and not value.strip():
        raise InvalidPricingConfigError(f"{field_name} không được để trống.")

    try:
        rate = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise InvalidPricingConfigError(f"{field_name} không phải là số thập phân hợp lệ.") from exc

    if not rate.is_finite():
        raise InvalidPricingConfigError(f"{field_name} phải là số hữu hạn.")

    if allow_zero:
        if rate < Decimal("0") or rate > Decimal("1"):
            raise InvalidPricingConfigError(f"{field_name} phải nằm trong đoạn [0, 1].")
    else:
        if rate <= Decimal("0") or rate > Decimal("1"):
            raise InvalidPricingConfigError(f"{field_name} phải nằm trong khoảng (0, 1].")
    return rate


def validate_policy_config(config) -> None:
    """Kiểm tra cấu trúc và miền giá trị JSON của PricingPolicy.config."""
    if not isinstance(config, dict):
        raise InvalidPricingConfigError("Cấu hình chính sách giá phải là một JSON object.")

    # 1. Tỷ lệ phụ thu cuối tuần và danh sách thứ cuối tuần (0=Thứ 2 .. 6=Chủ nhật).
    if "weekend_rate" not in config:
        raise InvalidPricingConfigError("Thiếu trường weekend_rate.")
    _parse_rate(config["weekend_rate"], "weekend_rate", allow_zero=True)

    weekend_weekdays = config.get("weekend_weekdays")
    if not isinstance(weekend_weekdays, list):
        raise InvalidPricingConfigError("weekend_weekdays phải là danh sách số nguyên từ 0 đến 6.")
    seen_weekdays = set()
    for weekday in weekend_weekdays:
        if type(weekday) is not int or not (0 <= weekday <= 6):
            raise InvalidPricingConfigError("Mỗi phần tử trong weekend_weekdays phải là số nguyên từ 0 đến 6.")
        if weekday in seen_weekdays:
            raise InvalidPricingConfigError("weekend_weekdays không được chứa giá trị trùng lặp.")
        seen_weekdays.add(weekday)

    # 2. Tỷ lệ phụ thu theo ca tiệc: bắt buộc có đủ LUNCH và DINNER.
    shift_rates = config.get("shift_rates")
    if not isinstance(shift_rates, dict):
        raise InvalidPricingConfigError("shift_rates phải là JSON object gồm hai ca LUNCH và DINNER.")
    for shift in REQUIRED_SHIFTS:
        if shift not in shift_rates:
            raise InvalidPricingConfigError(f"shift_rates thiếu ca {shift}.")
        _parse_rate(shift_rates[shift], f"shift_rates.{shift}", allow_zero=True)
    extra_shifts = set(shift_rates.keys()) - set(REQUIRED_SHIFTS)
    if extra_shifts:
        raise InvalidPricingConfigError("shift_rates chỉ được chứa hai ca LUNCH và DINNER.")

    # 3. Danh sách ngày lễ (định dạng YYYY-MM-DD) và tỷ lệ phụ thu ngày lễ.
    holiday_dates = config.get("holiday_dates")
    if not isinstance(holiday_dates, list):
        raise InvalidPricingConfigError("holiday_dates phải là danh sách chuỗi ngày YYYY-MM-DD.")
    seen_holidays = set()
    for raw_day in holiday_dates:
        if not isinstance(raw_day, str) or len(raw_day) != 10:
            raise InvalidPricingConfigError("Mỗi ngày trong holiday_dates phải theo định dạng YYYY-MM-DD.")
        try:
            parsed_day = date.fromisoformat(raw_day)
        except ValueError as exc:
            raise InvalidPricingConfigError(f"Ngày lễ không hợp lệ: {raw_day}.") from exc
        if parsed_day.isoformat() != raw_day:
            raise InvalidPricingConfigError(f"Ngày lễ không đúng chuẩn YYYY-MM-DD: {raw_day}.")
        if raw_day in seen_holidays:
            raise InvalidPricingConfigError(f"Ngày lễ bị trùng lặp: {raw_day}.")
        seen_holidays.add(raw_day)

    if "holiday_rate" not in config:
        raise InvalidPricingConfigError("Thiếu trường holiday_rate.")
    _parse_rate(config["holiday_rate"], "holiday_rate", allow_zero=True)

    # 4. Tỷ lệ cọc (0 < deposit_rate <= 1) và số giờ giữ chỗ (> 0).
    if "deposit_rate" not in config:
        raise InvalidPricingConfigError("Thiếu trường deposit_rate.")
    _parse_rate(config["deposit_rate"], "deposit_rate", allow_zero=False)

    hold_hours = config.get("hold_hours")
    if type(hold_hours) is not int or hold_hours <= 0:
        raise InvalidPricingConfigError("hold_hours phải là số nguyên dương lớn hơn 0.")

    # 5. Quy tắc hoàn cọc theo số ngày hủy trước tiệc.
    refund_rules = config.get("refund_rules")
    if not isinstance(refund_rules, list) or not refund_rules:
        raise InvalidPricingConfigError("refund_rules phải là danh sách không rỗng.")
    seen_days = set()
    for rule in refund_rules:
        if not isinstance(rule, dict):
            raise InvalidPricingConfigError("Mỗi phần tử trong refund_rules phải là JSON object.")
        min_days = rule.get("min_days_before")
        if type(min_days) is not int or min_days < 0:
            raise InvalidPricingConfigError("min_days_before phải là số nguyên không âm.")
        if min_days in seen_days:
            raise InvalidPricingConfigError("refund_rules không được trùng mốc min_days_before.")
        seen_days.add(min_days)

        if "refund_rate" not in rule:
            raise InvalidPricingConfigError("Mỗi quy tắc hoàn cọc phải có trường refund_rate.")
        _parse_rate(rule["refund_rate"], "refund_rate", allow_zero=True)


def validate_promotion_rules(rules) -> None:
    """Kiểm tra cấu trúc và miền giá trị JSON của Promotion.rules."""
    if not isinstance(rules, dict):
        raise InvalidPricingConfigError("Quy tắc khuyến mãi phải là một JSON object.")

    discount_type = rules.get("discount_type")
    if discount_type not in ("PERCENT", "FIXED"):
        raise InvalidPricingConfigError("discount_type phải là PERCENT hoặc FIXED.")

    if "value" not in rules:
        raise InvalidPricingConfigError("Thiếu giá trị giảm giá value.")

    value = rules["value"]
    if discount_type == "PERCENT":
        _parse_rate(value, "value", allow_zero=False)
    else:
        if type(value) is not int or value <= 0:
            raise InvalidPricingConfigError("Với loại FIXED, value phải là số nguyên dương (VNĐ).")

    max_discount = rules.get("max_discount")
    if max_discount is not None and (type(max_discount) is not int or max_discount < 0):
        raise InvalidPricingConfigError("max_discount phải là số nguyên không âm hoặc null.")

    min_tables = rules.get("min_tables")
    if min_tables is not None and (type(min_tables) is not int or min_tables < 1):
        raise InvalidPricingConfigError("min_tables phải là số nguyên dương lớn hơn hoặc bằng 1 hoặc null.")

    min_subtotal = rules.get("min_subtotal")
    if min_subtotal is not None and (type(min_subtotal) is not int or min_subtotal < 0):
        raise InvalidPricingConfigError("min_subtotal phải là số nguyên không âm hoặc null.")
