from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.bookings.models import Booking, BookingServiceLine
from apps.catalog.models import ExtraService, Hall, MenuPackage
from apps.payments.models import Payment
from apps.pricing.engine.pricing import PricingEngine
from apps.pricing.models import PricingPolicy, Promotion
from apps.pricing.services.policies import activate_policy

User = get_user_model()

# Mật khẩu demo đạt toàn bộ bộ kiểm tra mật khẩu của Django và thống nhất cho các tài khoản mẫu.
DEMO_PASSWORD = "TiecCuoi@2026"

DEMO_USERS = [
    {
        "username": "admin",
        "email": "admin@nhahangtieccuoi.vn",
        "phone": "0901000001",
        "role": User.Role.SUPER_ADMIN,
        "first_name": "Quản trị",
        "last_name": "Hệ thống",
    },
    {
        "username": "quanly",
        "email": "quanly@nhahangtieccuoi.vn",
        "phone": "0901000002",
        "role": User.Role.MANAGER,
        "first_name": "Nguyễn Văn",
        "last_name": "Minh",
    },
    {
        "username": "khach1",
        "email": "khach1@nhahangtieccuoi.vn",
        "phone": "0901000003",
        "role": User.Role.CUSTOMER,
        "first_name": "Trần Thị",
        "last_name": "Lan Anh",
    },
    {
        "username": "khach2",
        "email": "khach2@nhahangtieccuoi.vn",
        "phone": "0901000004",
        "role": User.Role.CUSTOMER,
        "first_name": "Lê Hoàng",
        "last_name": "Nam",
    },
]

DEMO_HALLS = [
    {
        "code": "HALL-HS",
        "name": "Sảnh Hoa Sen",
        "description": "Sảnh tiệc ấm cúng mang phong cách truyền thống Việt Nam, phù hợp tiệc báo hỷ và gia đình.",
        "min_tables": 10,
        "max_tables": 25,
    },
    {
        "code": "HALL-NL",
        "name": "Sảnh Ngọc Lan",
        "description": "Sảnh tiệc thanh lịch với hệ thống đèn chùm pha lê và sân khấu tiêu chuẩn.",
        "min_tables": 15,
        "max_tables": 35,
    },
    {
        "code": "HALL-AD",
        "name": "Sảnh Ánh Dương",
        "description": "Sảnh tiệc ngập tràn ánh sáng tự nhiên với cửa kính toàn cảnh hướng khu vườn.",
        "min_tables": 20,
        "max_tables": 45,
    },
    {
        "code": "HALL-BD",
        "name": "Sảnh Bạch Dương",
        "description": "Sảnh tiệc hiện đại trần cao 7m, trang bị âm thanh ánh sáng chuyên nghiệp.",
        "min_tables": 25,
        "max_tables": 55,
    },
    {
        "code": "HALL-HG",
        "name": "Sảnh Hoàng Gia",
        "description": "Sảnh tiệc sang trọng phong cách châu Âu cổ điển dành cho tiệc cưới quy mô lớn.",
        "min_tables": 35,
        "max_tables": 70,
    },
    {
        "code": "HALL-PH",
        "name": "Sảnh Phượng Hoàng",
        "description": "Đại sảnh tráng lệ bậc nhất nhà hàng với sức chứa lên đến 80 bàn và lối đón khách riêng.",
        "min_tables": 45,
        "max_tables": 80,
    },
]

DEMO_MENU_PACKAGES = [
    {
        "code": "MENU-TD",
        "name": "Thực đơn Truyền Thống",
        "description": "Thực đơn tiệc cưới đậm đà hương vị Việt Nam gồm 7 món khai vị, món chính và tráng miệng.",
        "dishes": [
            "Khai vị: Gỏi ngó sen tôm thịt & Chả giò hải sản",
            "Món chính: Gà quay mật ong ăn kèm bánh bao",
            "Món chính: Cá chẽm hấp Hồng Kông",
            "Món chính: Bò nấu tiêu xanh ăn kèm bánh mì",
            "Món chính: Lẩu thái hải sản bún tươi",
            "Tráng miệng: Chè hạt sen long nhãn",
        ],
        "price_config": {
            "base_price_per_table": 3_500_000,
            "tiers": [
                {"min_tables": 25, "price_per_table": 3_350_000},
                {"min_tables": 45, "price_per_table": 3_200_000},
            ],
        },
    },
    {
        "code": "MENU-TC",
        "name": "Thực đơn Tiêu Chuẩn",
        "description": "Thực đơn cân bằng giữa ẩm thực Á - Âu, phù hợp đa số tiệc cưới tại nhà hàng.",
        "dishes": [
            "Khai vị: Súp cua măng tây & Gỏi tiến vua tôm càng",
            "Món chính: Tôm sú nướng muối ớt",
            "Món chính: Vịt quay Bắc Kinh bánh tráng",
            "Món chính: Bò lúc lắc khoai tây chiên",
            "Món chính: Cá tầm nướng riềng mẻ",
            "Món chính: Lẩu nấm hải sản tươi",
            "Tráng miệng: Panna cotta chanh dây",
        ],
        "price_config": {
            "base_price_per_table": 4_500_000,
            "tiers": [
                {"min_tables": 25, "price_per_table": 4_300_000},
                {"min_tables": 45, "price_per_table": 4_100_000},
            ],
        },
    },
    {
        "code": "MENU-CC",
        "name": "Thực đơn Cao Cấp",
        "description": "Thực đơn tuyển chọn nguyên liệu hải sản tươi sống và thịt nhập khẩu thượng hạng.",
        "dishes": [
            "Khai vị: Súp bào ngư vi cá & Salad cá hồi xông khói",
            "Món chính: Tôm hùm baby nướng bơ tỏi",
            "Món chính: Sườn cừu nướng thảo mộc",
            "Món chính: Cá mú đỏ hấp xì dầu",
            "Món chính: Gà Đông Tảo tiềm thuốc bắc",
            "Món chính: Lẩu hải sản cao cấp",
            "Tráng miệng: Bánh tiramisu Ý và trái cây tươi",
        ],
        "price_config": {
            "base_price_per_table": 5_500_000,
            "tiers": [
                {"min_tables": 25, "price_per_table": 5_250_000},
                {"min_tables": 45, "price_per_table": 5_000_000},
            ],
        },
    },
    {
        "code": "MENU-HG",
        "name": "Thực đơn Hoàng Gia",
        "description": "Thực đơn sang trọng với tôm hùm Alaska, bò Wagyu và tổ yến chưng cao cấp.",
        "dishes": [
            "Khai vị: Súp hải sâm bào ngư & Gỏi sò điệp Nhật sốt chanh leo",
            "Món chính: Tôm hùm Alaska đút lò phô mai",
            "Món chính: Bò Wagyu áp chảo sốt tiêu đen",
            "Món chính: Cá tuyết hấp nấm đông cô",
            "Món chính: Bồ câu quay da giòn",
            "Món chính: Lẩu cua hoàng đế",
            "Tráng miệng: Chè tổ yến đường phèn",
        ],
        "price_config": {
            "base_price_per_table": 6_500_000,
            "tiers": [
                {"min_tables": 30, "price_per_table": 6_200_000},
                {"min_tables": 50, "price_per_table": 5_900_000},
            ],
        },
    },
    {
        "code": "MENU-TDV",
        "name": "Thực đơn Thượng Đỉnh VIP",
        "description": "Thực đơn đặc biệt cao cấp nhất dành cho đại tiệc cưới quy mô lớn và tiếp khách VIP.",
        "dishes": [
            "Khai vị: Súp vi cá hải sâm thượng hạng & Gan ngỗng áp chảo sốt phúc bồn tử",
            "Món chính: Tôm hùm bông nướng phô mai Truffle",
            "Món chính: Thăn nội bò Wagyu A5 nướng đá",
            "Món chính: Cá mặt quỷ hấp tàu xì",
            "Món chính: Bào ngư Úc sốt dầu hào cải thìa",
            "Món chính: Lẩu bào ngư hải sản thượng hạng",
            "Tráng miệng: Bánh mousse socola Bỉ và tổ yến chưng táo đỏ",
        ],
        "price_config": {
            "base_price_per_table": 7_500_000,
            "tiers": [
                {"min_tables": 30, "price_per_table": 7_150_000},
                {"min_tables": 50, "price_per_table": 6_800_000},
            ],
        },
    },
]

DEMO_EXTRA_SERVICES = [
    {
        "code": "SVC-MC",
        "name": "MC dẫn chương trình song ngữ",
        "description": "MC chuyên nghiệp dẫn nghi lễ cưới song ngữ Việt - Anh trọn gói buổi tiệc.",
        "unit": ExtraService.Unit.PACKAGE,
        "price_config": {"unit_price": 6_000_000},
    },
    {
        "code": "SVC-HOA",
        "name": "Trang trí hoa tươi toàn sảnh",
        "description": "Trang trí cổng hoa, lối đi sân khấu, bàn gallery và hoa bàn tiệc bằng hoa tươi nhập khẩu.",
        "unit": ExtraService.Unit.PACKAGE,
        "price_config": {"unit_price": 18_000_000},
    },
    {
        "code": "SVC-PHIM",
        "name": "Quay phim phóng sự cưới 4K",
        "description": "Ekip 2 máy quay phim phóng sự trọn buổi tiệc kèm dựng phim highlight 4K.",
        "unit": ExtraService.Unit.PACKAGE,
        "price_config": {"unit_price": 12_000_000},
    },
    {
        "code": "SVC-CHUP",
        "name": "Chụp ảnh tiệc cưới chuyên nghiệp",
        "description": "Nhiếp ảnh gia chụp phóng sự và ảnh truyền thống, bàn giao toàn bộ ảnh đã chỉnh màu.",
        "unit": ExtraService.Unit.PACKAGE,
        "price_config": {"unit_price": 8_000_000},
    },
    {
        "code": "SVC-NHAC",
        "name": "Ban nhạc Acoustic biểu diễn",
        "description": "Ban nhạc 4 thành viên biểu diễn trực tiếp phục vụ đón khách và khai tiệc (tính theo giờ).",
        "unit": ExtraService.Unit.HOUR,
        "price_config": {"unit_price": 3_500_000},
    },
    {
        "code": "SVC-LED",
        "name": "Thuê màn hình LED sân khấu P3",
        "description": "Màn hình LED độ phân giải cao kèm kỹ thuật viên vận hành trình chiếu (tính theo giờ).",
        "unit": ExtraService.Unit.HOUR,
        "price_config": {"unit_price": 2_500_000},
    },
    {
        "code": "SVC-RUOU",
        "name": "Tháp rượu Champagne và khói lạnh",
        "description": "Tháp ly pha lê 5 tầng kèm 2 chai Champagne và hiệu ứng khói lạnh sân khấu.",
        "unit": ExtraService.Unit.UNIT,
        "price_config": {"unit_price": 1_500_000},
    },
    {
        "code": "SVC-BANH",
        "name": "Bánh cưới 5 tầng thiết kế riêng",
        "description": "Bánh kem cưới 5 tầng trang trí theo tông màu chủ đạo của buổi tiệc.",
        "unit": ExtraService.Unit.UNIT,
        "price_config": {"unit_price": 4_000_000},
    },
]

DEMO_POLICIES = [
    {
        "code": "POL-2026-STD",
        "name": "Chính sách giá chuẩn 2026",
        "activate": True,
        "config": {
            "weekend_rate": "0.10",
            "weekend_weekdays": [5, 6],
            "shift_rates": {"LUNCH": "0.00", "DINNER": "0.05"},
            "holiday_dates": [
                "2026-04-30",
                "2026-05-01",
                "2026-09-02",
                "2027-01-01",
                "2027-04-30",
                "2027-05-01",
                "2027-09-02",
            ],
            "holiday_rate": "0.20",
            "deposit_rate": "0.30",
            "hold_hours": 24,
            "refund_rules": [
                {"min_days_before": 30, "refund_rate": "1.00"},
                {"min_days_before": 15, "refund_rate": "0.50"},
                {"min_days_before": 0, "refund_rate": "0.00"},
            ],
        },
    },
    {
        "code": "POL-2026-PEAK",
        "name": "Chính sách giá mùa cưới cao điểm",
        "activate": False,
        "config": {
            "weekend_rate": "0.15",
            "weekend_weekdays": [5, 6],
            "shift_rates": {"LUNCH": "0.00", "DINNER": "0.08"},
            "holiday_dates": [
                "2026-04-30",
                "2026-05-01",
                "2026-09-02",
                "2027-01-01",
                "2027-04-30",
                "2027-05-01",
                "2027-09-02",
            ],
            "holiday_rate": "0.25",
            "deposit_rate": "0.35",
            "hold_hours": 24,
            "refund_rules": [
                {"min_days_before": 30, "refund_rate": "0.80"},
                {"min_days_before": 15, "refund_rate": "0.40"},
                {"min_days_before": 0, "refund_rate": "0.00"},
            ],
        },
    },
]


class Command(BaseCommand):
    help = "Tạo bộ dữ liệu mẫu tiếng Việt (VNĐ) chạy idempotent phục vụ demo và kiểm thử IE221."

    @transaction.atomic
    def handle(self, *args, **options):
        """Khởi tạo đồng bộ tài khoản, danh mục, chính sách giá, khuyến mãi và đơn đặt tiệc mẫu."""
        today = timezone.localdate()
        now = timezone.now()

        users = self._seed_users()
        halls = self._seed_halls()
        menus = self._seed_menu_packages()
        services = self._seed_extra_services()
        active_policy = self._seed_policies()
        promotions = self._seed_promotions(today)
        bookings_count, payments_count = self._seed_bookings_and_payments(
            today=today,
            now=now,
            users=users,
            halls=halls,
            menus=menus,
            services=services,
            policy=active_policy,
            promotions=promotions,
        )

        self.stdout.write(
            self.style.SUCCESS(
                "Đã khởi tạo dữ liệu mẫu thành công: "
                f"{len(users)} tài khoản, {len(halls)} sảnh tiệc, {len(menus)} thực đơn, "
                f"{len(services)} dịch vụ, {len(DEMO_POLICIES)} chính sách giá, "
                f"{len(promotions)} khuyến mãi, {bookings_count} đơn đặt tiệc, {payments_count} giao dịch."
            )
        )

    def _seed_users(self) -> dict:
        """Tạo 4 tài khoản demo đủ 3 vai trò SUPER_ADMIN, MANAGER, CUSTOMER."""
        seeded = {}
        for item in DEMO_USERS:
            user, _ = User.objects.get_or_create(
                username=item["username"],
                defaults={
                    "email": item["email"],
                    "phone": item["phone"],
                    "role": item["role"],
                    "first_name": item["first_name"],
                    "last_name": item["last_name"],
                    "is_active": True,
                },
            )
            user.email = item["email"]
            user.phone = item["phone"]
            user.role = item["role"]
            user.first_name = item["first_name"]
            user.last_name = item["last_name"]
            user.is_active = True
            user.set_password(DEMO_PASSWORD)
            user.save()
            seeded[user.username] = user
        return seeded

    def _seed_halls(self) -> dict:
        """Tạo 6 sảnh tiệc tiếng Việt có sức chứa từ 10 đến 80 bàn."""
        seeded = {}
        for item in DEMO_HALLS:
            hall, _ = Hall.objects.update_or_create(
                code=item["code"],
                defaults={
                    "name": item["name"],
                    "description": item["description"],
                    "min_tables": item["min_tables"],
                    "max_tables": item["max_tables"],
                    "is_active": True,
                },
            )
            hall.full_clean()
            seeded[hall.code] = hall
        return seeded

    def _seed_menu_packages(self) -> dict:
        """Tạo 5 gói thực đơn tiếng Việt từ 3.500.000 đến 7.500.000 VNĐ/bàn kèm bậc giảm giá."""
        seeded = {}
        for item in DEMO_MENU_PACKAGES:
            menu, _ = MenuPackage.objects.update_or_create(
                code=item["code"],
                defaults={
                    "name": item["name"],
                    "description": item["description"],
                    "dishes": item["dishes"],
                    "price_config": item["price_config"],
                    "is_active": True,
                },
            )
            menu.full_clean()
            seeded[menu.code] = menu
        return seeded

    def _seed_extra_services(self) -> dict:
        """Tạo 8 dịch vụ cộng thêm tiếng Việt đủ 3 đơn vị PACKAGE, HOUR và UNIT."""
        seeded = {}
        for item in DEMO_EXTRA_SERVICES:
            service, _ = ExtraService.objects.update_or_create(
                code=item["code"],
                defaults={
                    "name": item["name"],
                    "description": item["description"],
                    "unit": item["unit"],
                    "price_config": item["price_config"],
                    "is_active": True,
                },
            )
            service.full_clean()
            seeded[service.code] = service
        return seeded

    def _seed_policies(self) -> PricingPolicy:
        """Tạo 2 chính sách giá và kích hoạt bản chuẩn bằng activate_policy() để bảo đảm duy nhất 1 bản active."""
        active_target = None
        for item in DEMO_POLICIES:
            policy = PricingPolicy.objects.filter(code=item["code"]).first()
            if policy is None:
                policy = PricingPolicy(
                    code=item["code"],
                    name=item["name"],
                    config=item["config"],
                    is_active=False,
                )
            else:
                policy.name = item["name"]
                policy.config = item["config"]
            policy.full_clean()
            policy.save()
            if item["activate"]:
                active_target = policy
        return activate_policy(active_target.pk)

    def _seed_promotions(self, today) -> dict:
        """Tạo 3 mã khuyến mãi: PERCENT có trần giảm, FIXED và mã đã hết hạn để kiểm thử biên."""
        promo_specs = [
            {
                "code": "UUDAI10",
                "name": "Ưu đãi tiệc cưới đặt sớm 10%",
                "start_date": today - timedelta(days=60),
                "end_date": today + timedelta(days=365),
                "rules": {
                    "discount_type": "PERCENT",
                    "value": "0.10",
                    "max_discount": 15_000_000,
                    "min_tables": 20,
                    "min_subtotal": 80_000_000,
                },
                "is_active": True,
            },
            {
                "code": "GIAM5TR",
                "name": "Giảm trực tiếp 5 triệu đồng",
                "start_date": today - timedelta(days=60),
                "end_date": today + timedelta(days=365),
                "rules": {
                    "discount_type": "FIXED",
                    "value": 5_000_000,
                    "max_discount": None,
                    "min_tables": 15,
                    "min_subtotal": 60_000_000,
                },
                "is_active": True,
            },
            {
                "code": "TET2025",
                "name": "Khuyến mãi mùa xuân đã hết hạn",
                "start_date": today - timedelta(days=200),
                "end_date": today - timedelta(days=30),
                "rules": {
                    "discount_type": "PERCENT",
                    "value": "0.15",
                    "max_discount": 20_000_000,
                    "min_tables": 20,
                    "min_subtotal": 100_000_000,
                },
                "is_active": True,
            },
        ]

        seeded = {}
        for item in promo_specs:
            promo, _ = Promotion.objects.update_or_create(
                code=item["code"],
                defaults={
                    "name": item["name"],
                    "start_date": item["start_date"],
                    "end_date": item["end_date"],
                    "rules": item["rules"],
                    "is_active": item["is_active"],
                },
            )
            promo.full_clean()
            seeded[promo.code] = promo
        return seeded

    def _seed_bookings_and_payments(
        self,
        *,
        today,
        now,
        users,
        halls,
        menus,
        services,
        policy,
        promotions,
    ) -> tuple[int, int]:
        """Tạo 5 đơn đặt tiệc đủ 5 trạng thái và các giao dịch mẫu dùng PricingEngine để khớp tuyệt đối công thức tiền."""
        manager = users["quanly"]
        booking_specs = [
            {
                "code": "BK-SEED-0001",
                "customer": users["khach1"],
                "hall": halls["HALL-HG"],
                "menu": menus["MENU-CC"],
                "promotion": promotions["UUDAI10"],
                "event_date": today - timedelta(days=5),
                "shift": "LUNCH",
                "table_count": 45,
                "contact_name": "Trần Thị Lan Anh",
                "contact_phone": "0901000003",
                "status": "COMPLETED",
                "hold_expires_at": now - timedelta(days=18),
                "services": [("SVC-MC", 1), ("SVC-HOA", 1)],
                "payments": [
                    {
                        "payment_type": "DEPOSIT",
                        "method": "BANK_TRANSFER",
                        "idempotency_key": "11111111-1111-4111-8111-111111111101",
                        "reference": "SEED-DEP-0001",
                        "paid_at": now - timedelta(days=20),
                    },
                    {
                        "payment_type": "FINAL",
                        "method": "BANK_TRANSFER",
                        "idempotency_key": "11111111-1111-4111-8111-111111111102",
                        "reference": "SEED-FIN-0001",
                        "paid_at": now - timedelta(days=4),
                    },
                ],
            },
            {
                "code": "BK-SEED-0002",
                "customer": users["khach2"],
                "hall": halls["HALL-AD"],
                "menu": menus["MENU-TC"],
                "promotion": promotions["GIAM5TR"],
                "event_date": today + timedelta(days=10),
                "shift": "DINNER",
                "table_count": 30,
                "contact_name": "Lê Hoàng Nam",
                "contact_phone": "0901000004",
                "status": "CONFIRMED",
                "hold_expires_at": now - timedelta(days=3),
                "services": [("SVC-NHAC", 3), ("SVC-CHUP", 1)],
                "payments": [
                    {
                        "payment_type": "DEPOSIT",
                        "method": "BANK_TRANSFER",
                        "idempotency_key": "22222222-2222-4222-8222-222222222201",
                        "reference": "SEED-DEP-0002",
                        "paid_at": now - timedelta(days=5),
                    },
                ],
            },
            {
                "code": "BK-SEED-0003",
                "customer": users["khach1"],
                "hall": halls["HALL-NL"],
                "menu": menus["MENU-TD"],
                "promotion": None,
                "event_date": today + timedelta(days=20),
                "shift": "LUNCH",
                "table_count": 25,
                "contact_name": "Trần Thị Lan Anh",
                "contact_phone": "0901000003",
                "status": "DEPOSITED",
                "hold_expires_at": now - timedelta(days=1),
                "services": [("SVC-RUOU", 2), ("SVC-BANH", 1)],
                "payments": [
                    {
                        "payment_type": "DEPOSIT",
                        "method": "CASH",
                        "idempotency_key": "33333333-3333-4333-8333-333333333301",
                        "reference": "SEED-DEP-0003",
                        "paid_at": now - timedelta(days=2),
                    },
                ],
            },
            {
                "code": "BK-SEED-0004",
                "customer": users["khach2"],
                "hall": halls["HALL-HS"],
                "menu": menus["MENU-TC"],
                "promotion": promotions["UUDAI10"],
                "event_date": today + timedelta(days=35),
                "shift": "DINNER",
                "table_count": 20,
                "contact_name": "Lê Hoàng Nam",
                "contact_phone": "0901000004",
                "status": "HOLD",
                "hold_expires_at": now + timedelta(hours=policy.config["hold_hours"]),
                "services": [("SVC-MC", 1), ("SVC-LED", 4)],
                "payments": [],
            },
            {
                "code": "BK-SEED-0005",
                "customer": users["khach1"],
                "hall": halls["HALL-BD"],
                "menu": menus["MENU-HG"],
                "promotion": None,
                "event_date": today + timedelta(days=40),
                "shift": "DINNER",
                "table_count": 40,
                "contact_name": "Trần Thị Lan Anh",
                "contact_phone": "0901000003",
                "status": "CANCELLED",
                "hold_expires_at": now - timedelta(days=8),
                "cancelled_at": now - timedelta(days=1),
                "cancellation_reason": "Gia đình thay đổi kế hoạch tổ chức sang tháng sau.",
                "services": [("SVC-PHIM", 1), ("SVC-HOA", 1)],
                "payments": [
                    {
                        "payment_type": "DEPOSIT",
                        "method": "BANK_TRANSFER",
                        "idempotency_key": "55555555-5555-4555-8555-555555555501",
                        "reference": "SEED-DEP-0005",
                        "paid_at": now - timedelta(days=10),
                    },
                    {
                        "payment_type": "REFUND",
                        "method": "BANK_TRANSFER",
                        "idempotency_key": "55555555-5555-4555-8555-555555555502",
                        "reference": "SEED-REF-0005",
                        "paid_at": now - timedelta(days=1),
                    },
                ],
            },
        ]

        booking_count = 0
        payment_count = 0

        for spec in booking_specs:
            booking = Booking.objects.filter(code=spec["code"]).first()
            if booking is None:
                service_pairs = [(services[svc_code], qty) for svc_code, qty in spec["services"]]
                quote = PricingEngine.calculate(
                    menu_package=spec["menu"],
                    services=service_pairs,
                    table_count=spec["table_count"],
                    event_date=spec["event_date"],
                    shift=spec["shift"],
                    policy=policy,
                    promotion=spec["promotion"],
                    hall=spec["hall"],
                )
                booking = Booking.objects.create(
                    code=spec["code"],
                    customer=spec["customer"],
                    hall=spec["hall"],
                    menu_package=spec["menu"],
                    pricing_policy=policy,
                    promotion=spec["promotion"],
                    event_date=spec["event_date"],
                    shift=spec["shift"],
                    table_count=spec["table_count"],
                    contact_name=spec["contact_name"],
                    contact_phone=spec["contact_phone"],
                    status=spec["status"],
                    hold_expires_at=spec["hold_expires_at"],
                    menu_unit_price=quote["menu_unit_price"],
                    menu_subtotal=quote["menu_subtotal"],
                    service_subtotal=quote["service_subtotal"],
                    surcharge_amount=quote["surcharge_amount"],
                    discount_amount=quote["discount_amount"],
                    total_amount=quote["total_amount"],
                    deposit_required=quote["deposit_required"],
                    pricing_snapshot=quote["pricing_snapshot"],
                    cancelled_at=spec.get("cancelled_at"),
                    cancellation_reason=spec.get("cancellation_reason", ""),
                )
                for line in quote["services"]:
                    BookingServiceLine.objects.create(
                        booking=booking,
                        service_id=line["service_id"],
                        quantity=line["quantity"],
                        service_name_snapshot=line["name"],
                        service_unit_snapshot=line["unit"],
                        unit_price=line["unit_price"],
                        line_total=line["line_total"],
                    )
            booking_count += 1

            # Tạo giao dịch mẫu tương ứng theo idempotency_key để bảo đảm chạy lại nhiều lần không trùng bản ghi.
            deposit_payment = Payment.objects.filter(
                booking=booking,
                payment_type="DEPOSIT",
                status="SUCCESS",
            ).first()
            for pay_spec in spec["payments"]:
                existing = Payment.objects.filter(idempotency_key=pay_spec["idempotency_key"]).first()
                if existing is not None:
                    if existing.payment_type == "DEPOSIT":
                        deposit_payment = existing
                    payment_count += 1
                    continue

                if pay_spec["payment_type"] == "DEPOSIT":
                    amount = booking.deposit_required
                    original_payment = None
                elif pay_spec["payment_type"] == "FINAL":
                    amount = booking.total_amount - booking.deposit_required
                    original_payment = None
                else:
                    # Tính đúng mức hoàn cọc từ pricing_snapshot tại thời điểm hủy đơn.
                    amount = PricingEngine.calculate_refundable_amount(
                        booking.pricing_snapshot,
                        booking.event_date,
                        timezone.localdate(booking.cancelled_at),
                        booking.deposit_required,
                    )
                    original_payment = deposit_payment

                created = Payment.objects.create(
                    booking=booking,
                    recorded_by=manager,
                    original_payment=original_payment,
                    payment_type=pay_spec["payment_type"],
                    method=pay_spec["method"],
                    status="SUCCESS",
                    amount=amount,
                    reference=pay_spec["reference"],
                    idempotency_key=pay_spec["idempotency_key"],
                    paid_at=pay_spec["paid_at"],
                )
                if created.payment_type == "DEPOSIT":
                    deposit_payment = created
                payment_count += 1

        return booking_count, payment_count
