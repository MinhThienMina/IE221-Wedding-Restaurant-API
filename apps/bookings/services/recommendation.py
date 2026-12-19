from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone

from apps.bookings.engine.recommendation import RecommendationEngine
from apps.bookings.exceptions import InvalidRecommendationInputError
from apps.bookings.models import Booking
from apps.catalog.models import ExtraService, Hall, MenuPackage
from apps.pricing.models import Promotion
from apps.pricing.services.policies import get_active_policy


class RecommendationService:
    """Service điều phối dữ liệu CSDL và gọi RecommendationEngine để gợi ý gói tiệc theo ngân sách."""

    SHIFTS = ("LUNCH", "DINNER")
    ALTERNATIVE_WINDOW_DAYS = 3

    @staticmethod
    def _occupied_hall_ids(event_date: date, shift: str, now) -> set[int]:
        """Lấy tập ID các sảnh đang bận tại (event_date, shift), bỏ qua đơn hủy và HOLD đã hết hạn."""
        active_bookings = Booking.objects.filter(
            event_date=event_date,
            shift=shift,
        ).exclude(
            Q(status="CANCELLED") | Q(status="HOLD", hold_expires_at__lte=now)
        )
        return set(active_bookings.values_list("hall_id", flat=True))

    @classmethod
    def _available_halls(cls, event_date: date, shift: str, table_count: int, now) -> list[Hall]:
        """Truy vấn các sảnh đang hoạt động, đủ sức chứa và còn trống tại ngày/ca yêu cầu."""
        occupied_ids = cls._occupied_hall_ids(event_date, shift, now)
        queryset = Hall.objects.filter(
            is_active=True,
            min_tables__lte=table_count,
            max_tables__gte=table_count,
        ).exclude(id__in=occupied_ids).order_by("pk")
        return list(queryset)

    @staticmethod
    def _load_services(service_requests: list[dict] | None) -> list[tuple[ExtraService, int]]:
        """Kiểm tra và nạp danh sách dịch vụ cộng thêm đang hoạt động từ CSDL."""
        if not service_requests:
            return []

        requested_ids = []
        seen_ids = set()
        for item in service_requests:
            service_id = item["service_id"]
            quantity = item["quantity"]
            if type(service_id) is not int or not (1 <= service_id <= RecommendationEngine.MAX_ID):
                raise InvalidRecommendationInputError("Mã dịch vụ cộng thêm vượt giới hạn cho phép.")
            if type(quantity) is not int or not (1 <= quantity <= RecommendationEngine.MAX_COUNT):
                raise InvalidRecommendationInputError(
                    f"Số lượng dịch vụ cộng thêm phải từ 1 đến {RecommendationEngine.MAX_COUNT}."
                )
            if service_id in seen_ids:
                raise InvalidRecommendationInputError(f"Dịch vụ cộng thêm bị trùng mã: {service_id}.")
            seen_ids.add(service_id)
            requested_ids.append(service_id)

        active_services = ExtraService.objects.filter(id__in=requested_ids, is_active=True)
        service_map = {service.id: service for service in active_services}

        missing_ids = [sid for sid in requested_ids if sid not in service_map]
        if missing_ids:
            raise InvalidRecommendationInputError(
                f"Dịch vụ cộng thêm không tồn tại hoặc đã ngừng cung cấp: {missing_ids}."
            )

        return [(service_map[item["service_id"]], item["quantity"]) for item in service_requests]

    @classmethod
    def _candidate_alternative_slots(cls, event_date: date, shift: str, today: date) -> list[tuple[date, str]]:
        """Sinh danh sách các (ngày, ca) lân cận trong khoảng ±3 ngày theo thứ tự gần ngày gốc nhất."""
        slots = []
        # Ưu tiên thử ca còn lại trong cùng ngày gốc trước (ví dụ tối → trưa để giảm phụ thu ca).
        for other_shift in cls.SHIFTS:
            if other_shift != shift:
                slots.append((event_date, other_shift))

        for offset in range(1, cls.ALTERNATIVE_WINDOW_DAYS + 1):
            for delta in (offset, -offset):
                try:
                    candidate_date = event_date + timedelta(days=delta)
                except OverflowError:
                    # Bỏ qua ngày nằm ngoài phạm vi hỗ trợ của kiểu date (vd 9999-12-31 + 1..3 ngày).
                    continue
                if candidate_date < today:
                    continue
                for candidate_shift in cls.SHIFTS:
                    slots.append((candidate_date, candidate_shift))
        return slots

    @classmethod
    def recommend(
        cls,
        event_date: date,
        shift: str,
        table_count: int,
        budget: int,
        services: list[dict] | None = None,
        strategy: str = RecommendationEngine.STRATEGY_BEST_VALUE,
        limit: int = 3,
    ) -> dict:
        """Gợi ý Top phương án đặt tiệc tối ưu; nếu kín lịch hoặc vượt ngân sách thì tìm ca/ngày lân cận."""
        now = timezone.now()
        today = timezone.localdate()
        if event_date < today:
            raise InvalidRecommendationInputError("Ngày tổ chức tiệc không được ở trong quá khứ.")
        if type(table_count) is not int or not (1 <= table_count <= RecommendationEngine.MAX_COUNT):
            raise InvalidRecommendationInputError(
                f"Số lượng bàn phải là số nguyên từ 1 đến {RecommendationEngine.MAX_COUNT}."
            )
        if type(budget) is not int or not (1 <= budget <= RecommendationEngine.MAX_AMOUNT):
            raise InvalidRecommendationInputError(
                f"Ngân sách phải là số nguyên từ 1 đến {RecommendationEngine.MAX_AMOUNT} (VNĐ)."
            )

        policy = get_active_policy()
        service_pairs = cls._load_services(services)
        menu_packages = list(MenuPackage.objects.filter(is_active=True).order_by("pk"))
        promotions = list(Promotion.objects.filter(is_active=True).order_by("pk"))

        halls = cls._available_halls(event_date, shift, table_count, now)
        recommendations = RecommendationEngine.recommend(
            halls=halls,
            menu_packages=menu_packages,
            services=service_pairs,
            table_count=table_count,
            event_date=event_date,
            shift=shift,
            budget=budget,
            policy=policy,
            promotions=promotions,
            strategy=strategy,
            limit=limit,
        )

        # Nếu ngày/ca khách chọn không tìm thấy phương án phù hợp, tự động gợi ý các ca/ngày trống lân cận.
        alternative_slots = []
        if not recommendations:
            for alt_date, alt_shift in cls._candidate_alternative_slots(event_date, shift, today):
                alt_halls = cls._available_halls(alt_date, alt_shift, table_count, now)
                if not alt_halls:
                    continue
                alt_options = RecommendationEngine.recommend(
                    halls=alt_halls,
                    menu_packages=menu_packages,
                    services=service_pairs,
                    table_count=table_count,
                    event_date=alt_date,
                    shift=alt_shift,
                    budget=budget,
                    policy=policy,
                    promotions=promotions,
                    strategy=strategy,
                    limit=1,
                )
                if alt_options:
                    best_alt = alt_options[0]
                    best_alt["rank"] = len(alternative_slots) + 1
                    alternative_slots.append(best_alt)
                    if len(alternative_slots) >= limit:
                        break

        return {
            "query": {
                "event_date": event_date.isoformat(),
                "shift": shift,
                "table_count": table_count,
                "budget": budget,
                "strategy": strategy,
                "limit": limit,
            },
            "recommendations": recommendations,
            "alternative_slots": alternative_slots,
        }
