from abc import ABC, abstractmethod
from copy import deepcopy
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from apps.pricing.exceptions import InvalidPricingConfigError


class DiscountStrategy(ABC):
    """Lớp trừu tượng cho chiến lược tính giảm giá khuyến mãi (OOP: Trừu tượng & Đa hình)."""

    def __init__(self, value, max_discount=None):
        self._value = value
        self._max_discount = max_discount

    @property
    def max_discount(self):
        """Mức giảm tối đa (VNĐ); None nghĩa là không giới hạn trần."""
        return self._max_discount

    @abstractmethod
    def calculate_raw_discount(self, subtotal: int) -> Decimal:
        """Tính số tiền giảm thô trước khi làm tròn và áp trần."""

    def calculate_discount(self, subtotal: int) -> int:
        """Tính số tiền giảm thực tế (số nguyên VNĐ), không vượt trần và không vượt subtotal."""
        raw_amount = PricingEngine.money(self.calculate_raw_discount(subtotal))
        if raw_amount < 0:
            raw_amount = 0
        if self._max_discount is not None:
            return min(subtotal, raw_amount, self._max_discount)
        return min(subtotal, raw_amount)


class PercentDiscount(DiscountStrategy):
    """Chiến lược giảm theo tỷ lệ phần trăm trên tổng tiền trước khuyến mãi."""

    def calculate_raw_discount(self, subtotal: int) -> Decimal:
        rate = Decimal(str(self._value))
        return rate * Decimal(subtotal)


class FixedDiscount(DiscountStrategy):
    """Chiến lược giảm một số tiền cố định (VNĐ)."""

    def calculate_raw_discount(self, subtotal: int) -> Decimal:
        return Decimal(str(self._value))


class PricingEngine:
    """Engine tính giá tiệc cưới và tiền hoàn cọc thuần Python (không truy vấn CSDL)."""

    @staticmethod
    def money(value) -> int:
        """Làm tròn số tiền về số nguyên VNĐ theo chuẩn ROUND_HALF_UP."""
        try:
            decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
            return int(decimal_value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise InvalidPricingConfigError("Giá trị tiền tệ không hợp lệ.") from exc

    @staticmethod
    def _to_date(value) -> date:
        """Chuyển đổi date, datetime hoặc chuỗi YYYY-MM-DD sang đối tượng date."""
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            try:
                return date.fromisoformat(value)
            except ValueError as exc:
                raise InvalidPricingConfigError(f"Ngày không đúng định dạng YYYY-MM-DD: {value}") from exc
        raise InvalidPricingConfigError("Kiểu dữ liệu ngày không hợp lệ.")

    @staticmethod
    def _get_field(obj, name, default=None):
        """Đọc giá trị theo tên trường từ cả dict lẫn đối tượng Django model."""
        if isinstance(obj, dict):
            return obj.get(name, default)
        return getattr(obj, name, default)

    @staticmethod
    def _extract_policy_config(policy) -> dict:
        """Lấy dict cấu hình JSON từ đối tượng PricingPolicy hoặc từ dict truyền trực tiếp."""
        if isinstance(policy, dict):
            if "config" in policy and "shift_rates" not in policy:
                config = policy["config"]
            else:
                config = policy
        else:
            config = getattr(policy, "config", None)

        if not isinstance(config, dict):
            raise InvalidPricingConfigError("Cấu hình chính sách giá phải là một JSON object.")
        return config

    @classmethod
    def _build_discount_strategy(cls, rules: dict) -> DiscountStrategy:
        """Khởi tạo lớp chiến lược giảm giá tương ứng với discount_type."""
        if not isinstance(rules, dict):
            raise InvalidPricingConfigError("Cấu hình khuyến mãi phải là một JSON object.")

        discount_type = rules.get("discount_type")
        value = rules.get("value")
        max_discount = rules.get("max_discount")

        if discount_type == "PERCENT":
            return PercentDiscount(value=value, max_discount=max_discount)
        if discount_type == "FIXED":
            return FixedDiscount(value=value, max_discount=max_discount)
        raise InvalidPricingConfigError("Loại khuyến mãi không hợp lệ.")

    @classmethod
    def _day_surcharge_rate(cls, policy_config: dict, event_date: date) -> Decimal:
        """Tính tỷ lệ phụ thu ngày: ngày lễ ưu tiên hơn cuối tuần (không cộng dồn)."""
        holiday_dates = policy_config.get("holiday_dates", [])
        if event_date.isoformat() in holiday_dates:
            return Decimal(str(policy_config["holiday_rate"]))

        weekend_weekdays = policy_config.get("weekend_weekdays", [])
        if event_date.weekday() in weekend_weekdays:
            return Decimal(str(policy_config["weekend_rate"]))

        return Decimal("0")

    @classmethod
    def _normalize_services(cls, services) -> list:
        """Chuẩn hóa danh sách dịch vụ cộng thêm thành các dòng snapshot có đủ đơn giá và thành tiền."""
        if not services:
            return []

        normalized = []
        for item in services:
            # Hỗ trợ 3 dạng đầu vào: tuple (ExtraService, qty), dict {"service": ..., "quantity": ...},
            # hoặc dict phẳng {"service_id": ..., "name": ..., "unit": ..., "unit_price": ..., "quantity": ...}.
            if isinstance(item, tuple) and len(item) == 2:
                service_obj, quantity = item
                service_id = cls._get_field(service_obj, "id")
                name = cls._get_field(service_obj, "name")
                unit = cls._get_field(service_obj, "unit")
                price_config = cls._get_field(service_obj, "price_config", {})
                unit_price = price_config["unit_price"] if isinstance(price_config, dict) else None
            elif isinstance(item, dict) and "service" in item:
                service_obj = item["service"]
                quantity = item.get("quantity")
                service_id = cls._get_field(service_obj, "id")
                name = cls._get_field(service_obj, "name")
                unit = cls._get_field(service_obj, "unit")
                price_config = cls._get_field(service_obj, "price_config", {})
                unit_price = price_config["unit_price"] if isinstance(price_config, dict) else None
            elif isinstance(item, dict):
                quantity = item.get("quantity")
                service_id = item.get("service_id", item.get("id"))
                name = item.get("name")
                unit = item.get("unit")
                if "unit_price" in item:
                    unit_price = item["unit_price"]
                else:
                    price_config = item.get("price_config", {})
                    unit_price = price_config.get("unit_price") if isinstance(price_config, dict) else None
            else:
                raise InvalidPricingConfigError("Định dạng danh sách dịch vụ cộng thêm không hợp lệ.")

            if type(quantity) is not int or quantity <= 0:
                raise InvalidPricingConfigError("Số lượng dịch vụ cộng thêm phải là số nguyên dương.")
            if type(unit_price) is not int or unit_price < 0:
                raise InvalidPricingConfigError("Đơn giá dịch vụ cộng thêm phải là số nguyên không âm.")

            line_total = quantity * unit_price
            normalized.append(
                {
                    "service_id": service_id,
                    "name": name,
                    "unit": unit,
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "line_total": line_total,
                }
            )
        return normalized

    @staticmethod
    def menu_price(config: dict, tables: int) -> int:
        """Chọn đơn giá mỗi bàn theo bậc số bàn cao nhất thỏa min_tables <= tables."""
        tiers = config.get("tiers", [])
        matching_tiers = [tier for tier in tiers if tier["min_tables"] <= tables]
        if matching_tiers:
            selected_tier = max(matching_tiers, key=lambda tier: tier["min_tables"])
            return selected_tier["price_per_table"]
        return config["base_price_per_table"]

    @classmethod
    def promotion_discount(cls, rules: dict, start, end, event_date, subtotal: int, tables: int):
        """Tính số tiền giảm khuyến mãi; trả None nếu đơn không thỏa điều kiện áp dụng."""
        start_date = cls._to_date(start)
        end_date = cls._to_date(end)
        target_date = cls._to_date(event_date)

        min_tables = rules.get("min_tables") or 0
        min_subtotal = rules.get("min_subtotal") or 0
        if not (start_date <= target_date <= end_date) or tables < min_tables or subtotal < min_subtotal:
            return None

        strategy = cls._build_discount_strategy(rules)
        return strategy.calculate_discount(subtotal)

    @classmethod
    def calculate(
        cls,
        menu_package,
        services,
        table_count: int,
        event_date,
        shift: str,
        policy,
        promotion=None,
        hall=None,
    ) -> dict:
        """Tính toàn bộ chi phí tiệc cưới, tiền cọc và sinh pricing_snapshot chuẩn."""
        if type(table_count) is not int or table_count < 1:
            raise InvalidPricingConfigError("Số lượng bàn phải là số nguyên dương.")

        target_date = cls._to_date(event_date)
        policy_config = cls._extract_policy_config(policy)

        shift_rates = policy_config.get("shift_rates")
        if not isinstance(shift_rates, dict) or shift not in shift_rates:
            raise InvalidPricingConfigError(f"Ca tiệc không hợp lệ hoặc chưa cấu hình phụ thu: {shift}")

        # 1. Tính tiền thực đơn theo bậc số bàn và tiền dịch vụ cộng thêm.
        menu_price_config = cls._get_field(menu_package, "price_config")
        if not isinstance(menu_price_config, dict):
            raise InvalidPricingConfigError("Gói thực đơn thiếu cấu hình giá price_config.")

        menu_unit_price = cls.menu_price(menu_price_config, table_count)
        menu_subtotal = menu_unit_price * table_count

        service_lines = cls._normalize_services(services)
        service_subtotal = sum(line["line_total"] for line in service_lines)

        # 2. Tính phụ thu ngày (lễ ưu tiên hơn cuối tuần) + phụ thu ca tiệc trên menu_subtotal.
        try:
            day_rate = cls._day_surcharge_rate(policy_config, target_date)
            shift_rate = Decimal(str(shift_rates[shift]))
            total_surcharge_rate = day_rate + shift_rate
            surcharge_amount = cls.money(Decimal(menu_subtotal) * total_surcharge_rate)
            deposit_rate = Decimal(str(policy_config["deposit_rate"]))
        except (KeyError, InvalidOperation, TypeError, ValueError) as exc:
            raise InvalidPricingConfigError("Cấu hình chính sách giá thiếu trường hoặc sai định dạng số.") from exc

        # 3. Áp khuyến mãi trên tổng trước giảm giá (thực đơn + dịch vụ + phụ thu).
        subtotal = menu_subtotal + service_subtotal + surcharge_amount
        discount_amount = 0
        promotion_snapshot = None

        if promotion is not None:
            promo_is_active = cls._get_field(promotion, "is_active", True)
            if promo_is_active:
                promo_rules = cls._get_field(promotion, "rules")
                promo_start = cls._to_date(cls._get_field(promotion, "start_date"))
                promo_end = cls._to_date(cls._get_field(promotion, "end_date"))
                applied_discount = cls.promotion_discount(
                    promo_rules,
                    promo_start,
                    promo_end,
                    target_date,
                    subtotal,
                    table_count,
                )
                if applied_discount is not None:
                    discount_amount = applied_discount
                    promotion_snapshot = {
                        "id": cls._get_field(promotion, "id"),
                        "code": cls._get_field(promotion, "code"),
                        "name": cls._get_field(promotion, "name"),
                        "start_date": promo_start.isoformat(),
                        "end_date": promo_end.isoformat(),
                        "rules": deepcopy(promo_rules),
                    }

        # 4. Tính tổng thanh toán cuối cùng và mức tiền cọc bắt buộc.
        total_amount = subtotal - discount_amount
        deposit_required = cls.money(Decimal(total_amount) * deposit_rate)

        hall_snapshot = None
        if hall is not None:
            hall_snapshot = {
                "id": cls._get_field(hall, "id"),
                "code": cls._get_field(hall, "code"),
                "name": cls._get_field(hall, "name"),
            }

        pricing_snapshot = {
            "hall": hall_snapshot,
            "menu_package": {
                "id": cls._get_field(menu_package, "id"),
                "code": cls._get_field(menu_package, "code"),
                "name": cls._get_field(menu_package, "name"),
                "unit_price": menu_unit_price,
            },
            "services": service_lines,
            "policy": deepcopy(policy_config),
            "promotion": promotion_snapshot,
            "event_date": target_date.isoformat(),
            "shift": shift,
            "table_count": table_count,
            "menu_unit_price": menu_unit_price,
            "menu_subtotal": menu_subtotal,
            "service_subtotal": service_subtotal,
            "surcharge_amount": surcharge_amount,
            "discount_amount": discount_amount,
            "total_amount": total_amount,
            "deposit_required": deposit_required,
        }

        return {
            "menu_unit_price": menu_unit_price,
            "menu_subtotal": menu_subtotal,
            "service_subtotal": service_subtotal,
            "surcharge_amount": surcharge_amount,
            "discount_amount": discount_amount,
            "total_amount": total_amount,
            "deposit_required": deposit_required,
            "services": service_lines,
            "pricing_snapshot": pricing_snapshot,
        }

    @classmethod
    def calculate_refundable_amount(cls, pricing_snapshot: dict, event_date, cancel_date, paid_amount: int) -> int:
        """Tính số tiền được hoàn khi hủy tiệc dựa trên refund_rules trong pricing_snapshot."""
        if type(paid_amount) is not int or paid_amount < 0:
            raise InvalidPricingConfigError("Số tiền đã thanh toán phải là số nguyên không âm.")
        if paid_amount == 0:
            return 0

        if not isinstance(pricing_snapshot, dict):
            raise InvalidPricingConfigError("Bản chụp giá pricing_snapshot không hợp lệ.")

        policy = pricing_snapshot.get("policy")
        if not isinstance(policy, dict) or not isinstance(policy.get("refund_rules"), list):
            raise InvalidPricingConfigError("Bản chụp giá thiếu danh sách quy tắc hoàn cọc refund_rules.")

        event_day = cls._to_date(event_date)
        cancel_day = cls._to_date(cancel_date)
        days_before = (event_day - cancel_day).days

        # Chọn mốc min_days_before lớn nhất thỏa điều kiện min_days_before <= days_before.
        matched_rules = []
        for rule in policy["refund_rules"]:
            if not isinstance(rule, dict):
                raise InvalidPricingConfigError("Quy tắc hoàn cọc trong bản chụp giá không hợp lệ.")
            min_days = rule.get("min_days_before")
            if type(min_days) is not int or min_days < 0:
                raise InvalidPricingConfigError("Mốc min_days_before trong quy tắc hoàn cọc không hợp lệ.")
            if min_days <= days_before:
                matched_rules.append(rule)
        if not matched_rules:
            return 0

        selected_rule = max(matched_rules, key=lambda rule: rule["min_days_before"])
        try:
            refund_rate = Decimal(str(selected_rule["refund_rate"]))
        except (KeyError, InvalidOperation, TypeError, ValueError) as exc:
            raise InvalidPricingConfigError("Tỷ lệ hoàn cọc trong bản chụp giá không hợp lệ.") from exc

        refundable = cls.money(Decimal(paid_amount) * refund_rate)
        return min(paid_amount, max(0, refundable))


# Wrapper tương thích ngược với các module đã import hàm cấp module từ PR #6 (ví dụ schedule.py).
def money(value) -> int:
    return PricingEngine.money(value)


def menu_price(config: dict, tables: int) -> int:
    return PricingEngine.menu_price(config, tables)


def promotion_discount(rules: dict, start, end, date, subtotal: int, tables: int):
    return PricingEngine.promotion_discount(rules, start, end, date, subtotal, tables)
