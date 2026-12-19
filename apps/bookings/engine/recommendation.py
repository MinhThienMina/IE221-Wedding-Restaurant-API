from abc import ABC, abstractmethod
from datetime import date

from apps.bookings.exceptions import InvalidRecommendationInputError
from apps.pricing.engine.pricing import PricingEngine


class RecommendationScorer(ABC):
    """Lớp trừu tượng chấm điểm và xếp hạng phương án đặt tiệc (OOP: Trừu tượng & Đa hình)."""

    @abstractmethod
    def sort_key(self, option: dict) -> tuple:
        """Trả về khóa sắp xếp tăng dần; phương án có khóa nhỏ hơn được xếp hạng cao hơn."""


class BestValueScorer(RecommendationScorer):
    """Ưu tiên gói thực đơn chất lượng cao nhất trong ngân sách, rồi đến mức giảm giá và chi phí."""

    def sort_key(self, option: dict) -> tuple:
        return (
            -option["menu_unit_price"],
            -option["discount_amount"],
            option["total_amount"],
            option["hall"]["max_tables"],
            option["hall"]["id"],
            option["menu_package"]["id"],
        )


class LowestCostScorer(RecommendationScorer):
    """Ưu tiên tổng chi phí thấp nhất, sau đó ưu tiên thực đơn tốt hơn và mức giảm cao hơn."""

    def sort_key(self, option: dict) -> tuple:
        return (
            option["total_amount"],
            -option["menu_unit_price"],
            -option["discount_amount"],
            option["hall"]["max_tables"],
            option["hall"]["id"],
            option["menu_package"]["id"],
        )


class RecommendationEngine:
    """Engine thuần Python gợi ý và tối ưu tổ hợp (sảnh, thực đơn, khuyến mãi) theo ngân sách."""

    STRATEGY_BEST_VALUE = "BEST_VALUE"
    STRATEGY_LOWEST_COST = "LOWEST_COST"
    STRATEGIES = (STRATEGY_BEST_VALUE, STRATEGY_LOWEST_COST)
    # Giới hạn số nguyên khớp kiểu cột PostgreSQL (BigAutoField, PositiveIntegerField, PositiveBigIntegerField).
    MAX_ID = 2**63 - 1
    MAX_COUNT = 2**31 - 1
    MAX_AMOUNT = 2**63 - 1

    @classmethod
    def _is_valid_quote(cls, quote: dict) -> bool:
        """Kiểm tra tổng tiền, tiền cọc và các thành phần tiền hợp lệ theo giới hạn PostgreSQL bigint."""
        subtotal = quote["menu_subtotal"] + quote["service_subtotal"] + quote["surcharge_amount"]
        if not (0 < quote["deposit_required"] <= quote["total_amount"] <= subtotal <= cls.MAX_AMOUNT):
            return False
        return all(
            0 <= line["unit_price"] <= cls.MAX_AMOUNT and 0 <= line["line_total"] <= cls.MAX_AMOUNT
            for line in quote["services"]
        )

    @staticmethod
    def _get_field(obj, name, default=None):
        """Đọc giá trị thuộc tính từ cả dict lẫn đối tượng Django model."""
        if isinstance(obj, dict):
            return obj.get(name, default)
        return getattr(obj, name, default)

    @classmethod
    def _build_scorer(cls, strategy: str) -> RecommendationScorer:
        """Khởi tạo chiến lược xếp hạng tương ứng với tham số strategy."""
        if strategy == cls.STRATEGY_BEST_VALUE:
            return BestValueScorer()
        if strategy == cls.STRATEGY_LOWEST_COST:
            return LowestCostScorer()
        raise InvalidRecommendationInputError("Chiến lược gợi ý không hợp lệ. Chỉ chấp nhận BEST_VALUE hoặc LOWEST_COST.")

    @classmethod
    def _best_quote_for_package(
        cls,
        hall,
        menu_package,
        services,
        table_count: int,
        event_date: date,
        shift: str,
        policy,
        promotions: list,
    ) -> tuple[dict, dict | None]:
        """Thử tất cả mã khuyến mãi đang hoạt động để chọn phương án giảm giá sâu nhất cho 1 tổ hợp."""
        # Tính trước phương án gốc không áp mã khuyến mãi.
        best_quote = PricingEngine.calculate(
            menu_package=menu_package,
            services=services,
            table_count=table_count,
            event_date=event_date,
            shift=shift,
            policy=policy,
            promotion=None,
            hall=hall,
        )
        best_promo = None

        for promo in promotions:
            if not cls._get_field(promo, "is_active", True):
                continue
            candidate = PricingEngine.calculate(
                menu_package=menu_package,
                services=services,
                table_count=table_count,
                event_date=event_date,
                shift=shift,
                policy=policy,
                promotion=promo,
                hall=hall,
            )
            applied_promo = candidate["pricing_snapshot"]["promotion"]
            # Bỏ qua mã làm tổng tiền/tiền cọc về 0 hoặc vượt giới hạn bigint để tiếp tục xét các mã hợp lệ.
            if (
                applied_promo is not None
                and cls._is_valid_quote(candidate)
                and candidate["discount_amount"] > best_quote["discount_amount"]
            ):
                best_quote = candidate
                best_promo = {
                    "id": applied_promo["id"],
                    "code": applied_promo["code"],
                    "name": applied_promo["name"],
                }

        return best_quote, best_promo

    @classmethod
    def recommend(
        cls,
        halls: list,
        menu_packages: list,
        services: list,
        table_count: int,
        event_date,
        shift: str,
        budget: int,
        policy,
        promotions: list | None = None,
        strategy: str = STRATEGY_BEST_VALUE,
        limit: int = 3,
    ) -> list[dict]:
        """Tổ hợp sảnh trống, gói thực đơn và khuyến mãi tốt nhất để trả về Top phương án vừa ngân sách."""
        if type(table_count) is not int or not (1 <= table_count <= cls.MAX_COUNT):
            raise InvalidRecommendationInputError(f"Số lượng bàn phải là số nguyên từ 1 đến {cls.MAX_COUNT}.")
        if type(budget) is not int or not (1 <= budget <= cls.MAX_AMOUNT):
            raise InvalidRecommendationInputError(f"Ngân sách phải là số nguyên từ 1 đến {cls.MAX_AMOUNT} (VNĐ).")
        if type(limit) is not int or not (1 <= limit <= 10):
            raise InvalidRecommendationInputError("Số lượng gợi ý (limit) phải từ 1 đến 10.")

        scorer = cls._build_scorer(strategy)
        target_date = PricingEngine._to_date(event_date)
        active_promotions = list(promotions or [])

        # Bước 1: Lọc các sảnh đang hoạt động và đáp ứng sức chứa min_tables <= table_count <= max_tables.
        eligible_halls = []
        for hall in halls:
            if not cls._get_field(hall, "is_active", True):
                continue
            min_tables = cls._get_field(hall, "min_tables")
            max_tables = cls._get_field(hall, "max_tables")
            if min_tables <= table_count <= max_tables:
                eligible_halls.append(hall)

        # Bước 2: Tổ hợp từng (sảnh trống, gói thực đơn) và chọn mã khuyến mãi tốt nhất bằng PricingEngine.
        candidates = []
        for hall in eligible_halls:
            for menu_package in menu_packages:
                if not cls._get_field(menu_package, "is_active", True):
                    continue
                quote, best_promo = cls._best_quote_for_package(
                    hall=hall,
                    menu_package=menu_package,
                    services=services,
                    table_count=table_count,
                    event_date=target_date,
                    shift=shift,
                    policy=policy,
                    promotions=active_promotions,
                )
                total_amount = quote["total_amount"]
                # Chỉ giữ phương án hợp lệ theo giới hạn CSDL (tổng/cọc > 0, <= bigint) và nằm trong ngân sách.
                if not cls._is_valid_quote(quote) or total_amount > budget:
                    continue

                candidates.append(
                    {
                        "hall": {
                            "id": cls._get_field(hall, "id"),
                            "code": cls._get_field(hall, "code"),
                            "name": cls._get_field(hall, "name"),
                            "min_tables": cls._get_field(hall, "min_tables"),
                            "max_tables": cls._get_field(hall, "max_tables"),
                        },
                        "menu_package": {
                            "id": cls._get_field(menu_package, "id"),
                            "code": cls._get_field(menu_package, "code"),
                            "name": cls._get_field(menu_package, "name"),
                        },
                        "promotion": best_promo,
                        "event_date": target_date.isoformat(),
                        "shift": shift,
                        "table_count": table_count,
                        "menu_unit_price": quote["menu_unit_price"],
                        "menu_subtotal": quote["menu_subtotal"],
                        "service_subtotal": quote["service_subtotal"],
                        "surcharge_amount": quote["surcharge_amount"],
                        "discount_amount": quote["discount_amount"],
                        "total_amount": total_amount,
                        "deposit_required": quote["deposit_required"],
                        "budget_remaining": budget - total_amount,
                    }
                )

        # Bước 3: Xếp hạng đa hình theo chiến lược đã chọn và gắn thứ hạng 1..limit.
        candidates.sort(key=scorer.sort_key)
        top_options = candidates[:limit]
        for index, option in enumerate(top_options, start=1):
            option["rank"] = index
        return top_options
