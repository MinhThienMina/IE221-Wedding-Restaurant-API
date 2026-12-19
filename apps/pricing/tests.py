from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.admin.sites import AdminSite
from django.core.exceptions import ValidationError
from django.test import RequestFactory, SimpleTestCase
from rest_framework.test import APITestCase

from apps.pricing.admin import PricingPolicyAdmin, PromotionAdmin
from apps.pricing.api.serializers import PricingPolicySerializer
from apps.pricing.engine.pricing import (
    DiscountStrategy,
    FixedDiscount,
    PercentDiscount,
    PricingEngine,
    menu_price,
    money,
    promotion_discount,
)
from apps.pricing.exceptions import ActivePolicyNotFoundError, InvalidPricingConfigError
from apps.pricing.models import PricingPolicy, Promotion
from apps.pricing.services.policies import activate_policy, get_active_policy
from apps.users.models import User


def sample_policy_config():
    return {
        "weekend_rate": "0.10",
        "weekend_weekdays": [5, 6],
        "shift_rates": {
            "LUNCH": "0",
            "DINNER": "0.10",
        },
        "holiday_dates": ["2027-04-30", "2027-05-01"],
        "holiday_rate": "0.15",
        "deposit_rate": "0.30",
        "hold_hours": 24,
        "refund_rules": [
            {"min_days_before": 30, "refund_rate": "1.0"},
            {"min_days_before": 14, "refund_rate": "0.5"},
            {"min_days_before": 0, "refund_rate": "0"},
        ],
    }


def sample_promotion_rules():
    return {
        "discount_type": "PERCENT",
        "value": "0.10",
        "max_discount": 5000000,
        "min_tables": 20,
        "min_subtotal": 50000000,
    }


class PriceBoundaries(SimpleTestCase):
    """Giữ các test biên từ PR #6 để đảm bảo tương thích ngược với wrapper cấp module."""

    def test_table_threshold(self):
        config = {"base_price_per_table": 100, "tiers": [{"min_tables": 30, "price_per_table": 80}]}
        self.assertEqual([menu_price(config, n) for n in (29, 30, 31)], [100, 80, 80])

    def test_cap_and_dates(self):
        start, end = date(2027, 1, 1), date(2027, 1, 31)
        rules = {"discount_type": "PERCENT", "value": "0.10", "max_discount": 100}
        for day in (start, end):
            for subtotal, expected in ((990, 99), (1000, 100), (1100, 100)):
                self.assertEqual(promotion_discount(rules, start, end, day, subtotal, 20), expected)
        for day in (start - timedelta(days=1), end + timedelta(days=1)):
            self.assertIsNone(promotion_discount(rules, start, end, day, 1000, 20))

    def test_nullable_limits_and_zero_cap(self):
        day = date(2027, 5, 1)
        rules = {
            "discount_type": "FIXED",
            "value": 150,
            "max_discount": None,
            "min_tables": None,
            "min_subtotal": None,
        }
        self.assertEqual(promotion_discount(rules, day, day, day, 100, 2), 100)
        rules["max_discount"] = 0
        self.assertEqual(promotion_discount(rules, day, day, day, 100, 2), 0)


class PricingEngineUnitTests(SimpleTestCase):
    """Unit test thuần Python cho PricingEngine, chiến lược giảm giá OOP và hoàn cọc."""

    def setUp(self):
        self.hall = SimpleNamespace(id=1, code="S01", name="Sảnh Sen")
        self.menu = SimpleNamespace(
            id=1,
            code="M01",
            name="Gói Sen",
            price_config={
                "base_price_per_table": 3000000,
                "tiers": [
                    {"min_tables": 20, "price_per_table": 2800000},
                    {"min_tables": 40, "price_per_table": 2500000},
                ],
            },
        )
        self.mc_service = SimpleNamespace(
            id=1,
            code="DV01",
            name="MC",
            unit="PACKAGE",
            price_config={"unit_price": 2000000},
        )
        self.policy = sample_policy_config()

    def test_oop_discount_strategies_polymorphism(self):
        strategies = [
            PercentDiscount(value="0.10", max_discount=500),
            FixedDiscount(value=700, max_discount=500),
        ]
        for strategy in strategies:
            self.assertIsInstance(strategy, DiscountStrategy)
        self.assertEqual([s.calculate_discount(4000) for s in strategies], [400, 500])

    def test_menu_price_multiple_tiers_boundaries(self):
        cfg = self.menu.price_config
        self.assertEqual(PricingEngine.menu_price(cfg, 19), 3000000)
        self.assertEqual(PricingEngine.menu_price(cfg, 20), 2800000)
        self.assertEqual(PricingEngine.menu_price(cfg, 21), 2800000)
        self.assertEqual(PricingEngine.menu_price(cfg, 39), 2800000)
        self.assertEqual(PricingEngine.menu_price(cfg, 40), 2500000)
        self.assertEqual(PricingEngine.menu_price(cfg, 41), 2500000)

    def test_holiday_overrides_weekend_no_stacking(self):
        # 2027-05-01 là Thứ 7 (weekday=5) đồng thời nằm trong holiday_dates -> chỉ tính holiday_rate 0.15.
        saturday_holiday = date(2027, 5, 1)
        self.assertEqual(saturday_holiday.weekday(), 5)

        result = PricingEngine.calculate(
            menu_package=self.menu,
            services=[(self.mc_service, 1)],
            table_count=10,
            event_date=saturday_holiday,
            shift="LUNCH",
            policy=self.policy,
            hall=self.hall,
        )
        # menu_subtotal = 10 * 3_000_000 = 30_000_000; phụ thu = 15% = 4_500_000 (không phải 25%).
        self.assertEqual(result["menu_subtotal"], 30000000)
        self.assertEqual(result["surcharge_amount"], 4500000)
        self.assertEqual(result["total_amount"], 36500000)
        self.assertEqual(result["deposit_required"], 10950000)

    def test_weekend_and_dinner_surcharge_with_round_half_up(self):
        # 2027-03-13 là Thứ 7 (không phải lễ): weekend 0.10 + DINNER 0.10 = 0.20.
        menu = SimpleNamespace(
            id=2,
            code="M02",
            name="Gói Test Làm Tròn",
            price_config={"base_price_per_table": 333, "tiers": []},
        )
        policy = sample_policy_config()
        policy["weekend_rate"] = "0.15"
        policy["shift_rates"]["DINNER"] = "0"
        policy["deposit_rate"] = "0.33"

        # 333 * 1 = 333; 333 * 0.15 = 49.95 -> ROUND_HALF_UP = 50.
        result = PricingEngine.calculate(
            menu_package=menu,
            services=[],
            table_count=1,
            event_date=date(2027, 3, 13),
            shift="DINNER",
            policy=policy,
        )
        self.assertEqual(result["surcharge_amount"], 50)
        self.assertEqual(result["total_amount"], 383)
        # 383 * 0.33 = 126.39 -> 126; kiểm tra thêm mốc đúng .5 bằng money()
        self.assertEqual(result["deposit_required"], 126)
        self.assertEqual(money("100.5"), 101)
        self.assertEqual(money("101.5"), 102)

    def test_calculate_with_percent_promotion_and_snapshot_contract(self):
        promo = SimpleNamespace(
            id=1,
            code="TIEC05",
            name="Ưu đãi mùa cưới",
            start_date=date(2027, 1, 1),
            end_date=date(2027, 12, 31),
            rules=sample_promotion_rules(),
            is_active=True,
        )
        # 2027-03-10 là Thứ 4 (ngày thường), ca LUNCH -> surcharge = 0.
        # 20 bàn -> bậc 20 bàn = 2_800_000 -> menu_subtotal = 56_000_000; service = 2_000_000; subtotal = 58_000_000.
        # 10% của 58_000_000 = 5_800_000 -> áp trần max_discount = 5_000_000.
        # total = 53_000_000; deposit = 30% = 15_900_000.
        result = PricingEngine.calculate(
            menu_package=self.menu,
            services=[{"service": self.mc_service, "quantity": 1}],
            table_count=20,
            event_date=date(2027, 3, 10),
            shift="LUNCH",
            policy=self.policy,
            promotion=promo,
            hall=self.hall,
        )
        self.assertEqual(result["menu_unit_price"], 2800000)
        self.assertEqual(result["menu_subtotal"], 56000000)
        self.assertEqual(result["service_subtotal"], 2000000)
        self.assertEqual(result["surcharge_amount"], 0)
        self.assertEqual(result["discount_amount"], 5000000)
        self.assertEqual(result["total_amount"], 53000000)
        self.assertEqual(result["deposit_required"], 15900000)

        snapshot = result["pricing_snapshot"]
        self.assertEqual(snapshot["hall"], {"id": 1, "code": "S01", "name": "Sảnh Sen"})
        self.assertEqual(
            snapshot["menu_package"],
            {"id": 1, "code": "M01", "name": "Gói Sen", "unit_price": 2800000},
        )
        self.assertEqual(
            snapshot["services"],
            [
                {
                    "service_id": 1,
                    "name": "MC",
                    "unit": "PACKAGE",
                    "quantity": 1,
                    "unit_price": 2000000,
                    "line_total": 2000000,
                }
            ],
        )
        self.assertEqual(snapshot["policy"], self.policy)
        self.assertEqual(snapshot["promotion"]["code"], "TIEC05")
        self.assertEqual(snapshot["promotion"]["start_date"], "2027-01-01")
        self.assertEqual(snapshot["promotion"]["end_date"], "2027-12-31")
        self.assertEqual(snapshot["promotion"]["rules"], sample_promotion_rules())
        self.assertEqual(snapshot["event_date"], "2027-03-10")
        self.assertEqual(snapshot["shift"], "LUNCH")
        self.assertEqual(snapshot["table_count"], 20)

    def test_promotion_not_applied_when_below_min_tables_or_min_subtotal(self):
        promo = SimpleNamespace(
            id=2,
            code="MIN20",
            name="Đơn từ 20 bàn và 50 triệu",
            start_date=date(2027, 1, 1),
            end_date=date(2027, 12, 31),
            rules=sample_promotion_rules(),
            is_active=True,
        )
        # Chỉ có 19 bàn (< min_tables=20) dù subtotal = 57_000_000 (>= 50_000_000).
        result_tables = PricingEngine.calculate(
            menu_package=self.menu,
            services=[],
            table_count=19,
            event_date=date(2027, 3, 10),
            shift="LUNCH",
            policy=self.policy,
            promotion=promo,
        )
        self.assertEqual(result_tables["discount_amount"], 0)
        self.assertIsNone(result_tables["pricing_snapshot"]["promotion"])

        # Đủ 20 bàn nhưng subtotal chỉ 40_000_000 (< min_subtotal=50_000_000).
        cheap_menu = SimpleNamespace(
            id=3,
            code="M03",
            name="Gói Tiết Kiệm",
            price_config={"base_price_per_table": 2000000, "tiers": []},
        )
        result_subtotal = PricingEngine.calculate(
            menu_package=cheap_menu,
            services=[],
            table_count=20,
            event_date=date(2027, 3, 10),
            shift="LUNCH",
            policy=self.policy,
            promotion=promo,
        )
        self.assertEqual(result_subtotal["discount_amount"], 0)
        self.assertIsNone(result_subtotal["pricing_snapshot"]["promotion"])

    def test_calculate_refundable_amount_all_thresholds(self):
        snapshot = {"policy": sample_policy_config()}
        event_date = date(2027, 6, 30)
        paid_amount = 18600000

        # Trước >= 30 ngày -> hoàn 100%
        self.assertEqual(
            PricingEngine.calculate_refundable_amount(snapshot, event_date, event_date - timedelta(days=45), paid_amount),
            18600000,
        )
        self.assertEqual(
            PricingEngine.calculate_refundable_amount(snapshot, event_date, event_date - timedelta(days=30), paid_amount),
            18600000,
        )
        # Trước 14..29 ngày -> hoàn 50%
        self.assertEqual(
            PricingEngine.calculate_refundable_amount(snapshot, event_date, event_date - timedelta(days=29), paid_amount),
            9300000,
        )
        self.assertEqual(
            PricingEngine.calculate_refundable_amount(snapshot, event_date, event_date - timedelta(days=14), paid_amount),
            9300000,
        )
        # Trước 0..13 ngày -> hoàn 0%
        self.assertEqual(
            PricingEngine.calculate_refundable_amount(snapshot, event_date, event_date - timedelta(days=13), paid_amount),
            0,
        )
        self.assertEqual(
            PricingEngine.calculate_refundable_amount(snapshot, event_date, event_date, paid_amount),
            0,
        )
        # Hủy sau ngày tiệc -> hoàn 0
        self.assertEqual(
            PricingEngine.calculate_refundable_amount(snapshot, event_date, event_date + timedelta(days=1), paid_amount),
            0,
        )
        # Chưa thanh toán -> hoàn 0
        self.assertEqual(
            PricingEngine.calculate_refundable_amount(snapshot, event_date, event_date - timedelta(days=40), 0),
            0,
        )

    def test_model_clean_rejects_invalid_json(self):
        # Policy sai: deposit_rate = 0, weekend_weekdays ngoài 0..6, shift_rates thiếu DINNER, hold_hours <= 0.
        bad_configs = [
            {**sample_policy_config(), "deposit_rate": "0"},
            {**sample_policy_config(), "weekend_rate": "1.2"},
            {**sample_policy_config(), "weekend_weekdays": [5, 7]},
            {**sample_policy_config(), "weekend_weekdays": [True]},
            {**sample_policy_config(), "shift_rates": {"LUNCH": "0"}},
            {**sample_policy_config(), "holiday_dates": ["2027-02-30"]},
            {**sample_policy_config(), "hold_hours": 0},
            {**sample_policy_config(), "refund_rules": []},
            {
                **sample_policy_config(),
                "refund_rules": [
                    {"min_days_before": 14, "refund_rate": "0.5"},
                    {"min_days_before": 14, "refund_rate": "0.8"},
                ],
            },
        ]
        for cfg in bad_configs:
            with self.subTest(cfg=cfg), self.assertRaises(ValidationError):
                PricingPolicy(code="BAD", name="Bad", config=cfg).clean()

        # Promotion sai: PERCENT = 0 hoặc > 1, FIXED không phải int dương, ngày kết thúc < ngày bắt đầu.
        bad_rules = [
            {"discount_type": "PERCENT", "value": "0"},
            {"discount_type": "PERCENT", "value": "1.5"},
            {"discount_type": "FIXED", "value": 0},
            {"discount_type": "FIXED", "value": "100000"},
            {"discount_type": "FIXED", "value": True},
            {"discount_type": "UNKNOWN", "value": 100},
            {"discount_type": "PERCENT", "value": "0.10", "min_tables": 0},
            {"discount_type": "PERCENT", "value": "0.10", "max_discount": -1},
        ]
        for rules in bad_rules:
            with self.subTest(rules=rules), self.assertRaises(ValidationError):
                Promotion(
                    code="BADP",
                    name="Bad Promo",
                    start_date=date(2027, 1, 1),
                    end_date=date(2027, 1, 31),
                    rules=rules,
                ).clean()

        with self.assertRaises(ValidationError):
            Promotion(
                code="BADDATE",
                name="Bad Date",
                start_date=date(2027, 2, 1),
                end_date=date(2027, 1, 1),
                rules=sample_promotion_rules(),
            ).clean()

    def test_invalid_shift_raises_custom_exception(self):
        with self.assertRaises(InvalidPricingConfigError):
            PricingEngine.calculate(
                menu_package=self.menu,
                services=[],
                table_count=10,
                event_date=date(2027, 3, 10),
                shift="NIGHT",
                policy=self.policy,
            )


class PricingAdminAPITests(APITestCase):
    """Integration test trên PostgreSQL cho dịch vụ chính sách giá, Admin và 8 API Super Admin."""

    def setUp(self):
        self.super_admin = User.objects.create_superuser("boss", "boss@test.org", "BossPass!2027", phone="0900000001")
        self.manager = User.objects.create_user("mgr", "mgr@test.org", "MgrPass!2027", phone="0900000002", role="MANAGER")
        self.customer = User.objects.create_user("cust", "cust@test.org", "CustPass!2027", phone="0900000003")

        self.policy_url = "/api/v1/admin/pricing-policies/"
        self.promo_url = "/api/v1/admin/promotions/"

    def test_get_active_policy_service_and_active_endpoint_when_empty(self):
        with self.assertRaises(ActivePolicyNotFoundError):
            get_active_policy()

        self.client.force_authenticate(self.customer)
        res = self.client.get("/api/v1/pricing/policies/active/")
        self.assertEqual(res.status_code, 404)

    def test_permissions_401_and_403_across_admin_pricing_endpoints(self):
        policy = PricingPolicy.objects.create(code="P1", name="Chính sách 1", config=sample_policy_config())
        promo = Promotion.objects.create(
            code="KM1",
            name="Khuyến mãi 1",
            start_date=date(2027, 1, 1),
            end_date=date(2027, 12, 31),
            rules=sample_promotion_rules(),
        )
        endpoints = [
            ("get", self.policy_url, None),
            ("post", self.policy_url, {"code": "P2", "name": "P2", "config": sample_policy_config()}),
            ("put", f"{self.policy_url}{policy.pk}/", {"code": "P1", "name": "Sửa", "config": sample_policy_config()}),
            ("post", f"{self.policy_url}{policy.pk}/activate/", {}),
            ("get", self.promo_url, None),
            (
                "post",
                self.promo_url,
                {
                    "code": "KM2",
                    "name": "KM2",
                    "start_date": "2027-01-01",
                    "end_date": "2027-12-31",
                    "rules": sample_promotion_rules(),
                },
            ),
            (
                "put",
                f"{self.promo_url}{promo.pk}/",
                {
                    "code": "KM1",
                    "name": "Sửa KM1",
                    "start_date": "2027-01-01",
                    "end_date": "2027-12-31",
                    "rules": sample_promotion_rules(),
                },
            ),
            ("delete", f"{self.promo_url}{promo.pk}/", None),
        ]

        # Chưa có JWT -> 401
        self.client.force_authenticate(user=None)
        for method, url, payload in endpoints:
            with self.subTest(role="anonymous", method=method, url=url):
                response = getattr(self.client, method)(url, payload, format="json")
                self.assertEqual(response.status_code, 401)

        # Customer và Manager -> 403
        for user in (self.customer, self.manager):
            self.client.force_authenticate(user=user)
            for method, url, payload in endpoints:
                with self.subTest(role=user.role, method=method, url=url):
                    response = getattr(self.client, method)(url, payload, format="json")
                    self.assertEqual(response.status_code, 403)

    def test_pricing_policy_crud_and_single_active_switch(self):
        self.client.force_authenticate(self.super_admin)

        # POST tạo mới mặc định is_active=False kể cả khi client cố truyền is_active=True.
        payload_1 = {
            "code": "POLICY_2027_A",
            "name": "Chính sách chuẩn 2027",
            "config": sample_policy_config(),
            "is_active": True,
        }
        res_create_1 = self.client.post(self.policy_url, payload_1, format="json")
        self.assertEqual(res_create_1.status_code, 201)
        self.assertFalse(res_create_1.data["is_active"])
        policy_1_id = res_create_1.data["id"]

        payload_2 = {
            "code": "POLICY_2027_B",
            "name": "Chính sách cao điểm 2027",
            "config": {**sample_policy_config(), "weekend_rate": "0.15"},
        }
        res_create_2 = self.client.post(self.policy_url, payload_2, format="json")
        self.assertEqual(res_create_2.status_code, 201)
        policy_2_id = res_create_2.data["id"]

        # GET danh sách trả đủ 2 bản ghi.
        res_list = self.client.get(self.policy_url)
        self.assertEqual(res_list.status_code, 200)
        self.assertEqual([item["code"] for item in res_list.data], ["POLICY_2027_A", "POLICY_2027_B"])

        # PUT cập nhật chính sách 1.
        updated_config = {**sample_policy_config(), "hold_hours": 48}
        res_put = self.client.put(
            f"{self.policy_url}{policy_1_id}/",
            {"code": "POLICY_2027_A", "name": "Chính sách chuẩn 2027 (mới)", "config": updated_config},
            format="json",
        )
        self.assertEqual(res_put.status_code, 200)
        self.assertEqual(res_put.data["name"], "Chính sách chuẩn 2027 (mới)")
        self.assertEqual(res_put.data["config"]["hold_hours"], 48)

        # Kích hoạt policy 1 -> chỉ policy 1 active.
        res_act_1 = self.client.post(f"{self.policy_url}{policy_1_id}/activate/", {}, format="json")
        self.assertEqual(res_act_1.status_code, 200)
        self.assertTrue(res_act_1.data["is_active"])
        self.assertEqual(get_active_policy().pk, policy_1_id)

        # Kích hoạt policy 2 -> policy 1 tự tắt, chỉ policy 2 active.
        res_act_2 = self.client.post(f"{self.policy_url}{policy_2_id}/activate/", {}, format="json")
        self.assertEqual(res_act_2.status_code, 200)
        self.assertTrue(res_act_2.data["is_active"])
        self.assertEqual(list(PricingPolicy.objects.filter(is_active=True).values_list("pk", flat=True)), [policy_2_id])

        # Kiểm tra endpoint active trả đúng policy 2.
        res_active = self.client.get("/api/v1/pricing/policies/active/")
        self.assertEqual(res_active.status_code, 200)
        self.assertEqual(res_active.data["code"], "POLICY_2027_B")

        # JSON sai định dạng trả 400.
        res_bad = self.client.post(
            self.policy_url,
            {"code": "POLICY_BAD", "name": "Lỗi", "config": {**sample_policy_config(), "hold_hours": -5}},
            format="json",
        )
        self.assertEqual(res_bad.status_code, 400)
        self.assertIn("config", res_bad.data)

    def test_promotion_crud_and_soft_delete(self):
        self.client.force_authenticate(self.super_admin)

        payload = {
            "code": "TIEC05",
            "name": "Ưu đãi mùa cưới",
            "start_date": "2027-01-01",
            "end_date": "2027-12-31",
            "rules": sample_promotion_rules(),
        }
        res_create = self.client.post(self.promo_url, payload, format="json")
        self.assertEqual(res_create.status_code, 201)
        self.assertTrue(res_create.data["is_active"])
        promo_id = res_create.data["id"]

        # GET danh sách khuyến mãi.
        res_list = self.client.get(self.promo_url)
        self.assertEqual(res_list.status_code, 200)
        self.assertEqual(len(res_list.data), 1)
        self.assertEqual(res_list.data[0]["code"], "TIEC05")

        # PUT cập nhật sang loại FIXED.
        res_put = self.client.put(
            f"{self.promo_url}{promo_id}/",
            {
                "code": "TIEC05",
                "name": "Giảm trực tiếp 3 triệu",
                "start_date": "2027-01-01",
                "end_date": "2027-06-30",
                "rules": {"discount_type": "FIXED", "value": 3000000, "min_tables": 15},
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(res_put.status_code, 200)
        self.assertEqual(res_put.data["rules"]["discount_type"], "FIXED")

        # Kiểm tra mã trước khi xóa mềm -> valid=True.
        res_check_before = self.client.post(
            "/api/v1/pricing/promotions/check/",
            {"code": "TIEC05", "event_date": "2027-03-10", "subtotal": 60000000, "table_count": 20},
            format="json",
        )
        self.assertEqual(res_check_before.data, {"valid": True, "discount_amount": 3000000})

        # DELETE -> xóa mềm (is_active=False), trả 204, bản ghi vẫn còn trong CSDL.
        res_delete = self.client.delete(f"{self.promo_url}{promo_id}/")
        self.assertEqual(res_delete.status_code, 204)
        promo = Promotion.objects.get(pk=promo_id)
        self.assertFalse(promo.is_active)

        # Kiểm tra mã sau khi xóa mềm -> valid=False.
        res_check_after = self.client.post(
            "/api/v1/pricing/promotions/check/",
            {"code": "TIEC05", "event_date": "2027-03-10", "subtotal": 60000000, "table_count": 20},
            format="json",
        )
        self.assertEqual(res_check_after.data, {"valid": False, "discount_amount": 0})

        # JSON rules sai định dạng và ngày kết thúc < ngày bắt đầu đều trả 400.
        res_bad_rules = self.client.post(
            self.promo_url,
            {
                "code": "BAD_RULES",
                "name": "Sai rules",
                "start_date": "2027-01-01",
                "end_date": "2027-12-31",
                "rules": {"discount_type": "PERCENT", "value": "1.5"},
            },
            format="json",
        )
        self.assertEqual(res_bad_rules.status_code, 400)
        self.assertIn("rules", res_bad_rules.data)

        res_bad_dates = self.client.post(
            self.promo_url,
            {
                "code": "BAD_DATES",
                "name": "Sai ngày",
                "start_date": "2027-12-31",
                "end_date": "2027-01-01",
                "rules": sample_promotion_rules(),
            },
            format="json",
        )
        self.assertEqual(res_bad_dates.status_code, 400)
        self.assertIn("end_date", res_bad_dates.data)

    def test_admin_disables_hard_delete_and_service_activates_safely(self):
        request = RequestFactory().get("/admin/")
        request.user = self.super_admin
        site = AdminSite()

        policy_admin = PricingPolicyAdmin(PricingPolicy, site)
        promo_admin = PromotionAdmin(Promotion, site)
        self.assertFalse(policy_admin.has_delete_permission(request))
        self.assertFalse(promo_admin.has_delete_permission(request))

        p1 = PricingPolicy.objects.create(code="ADM1", name="P1", config=sample_policy_config(), is_active=True)
        p2 = PricingPolicy.objects.create(code="ADM2", name="P2", config=sample_policy_config(), is_active=False)
        activated = activate_policy(p2.pk)
        p1.refresh_from_db()
        self.assertEqual(activated.pk, p2.pk)
        self.assertTrue(activated.is_active)
        self.assertFalse(p1.is_active)

    def test_put_inactive_policy_preserves_active_state_after_concurrent_activate(self):
        # A đang active, B inactive. PUT đọc B trước, sau đó B được kích hoạt đồng thời ->
        # PUT không được ghi đè is_active của B về False làm hệ thống mất chính sách active.
        self.client.force_authenticate(self.super_admin)
        policy_a = PricingPolicy.objects.create(code="RACE_A1", name="Policy A", config=sample_policy_config(), is_active=True)
        policy_b = PricingPolicy.objects.create(code="RACE_B1", name="Policy B", config=sample_policy_config(), is_active=False)

        original_is_valid = PricingPolicySerializer.is_valid
        triggered = {"done": False}

        def is_valid_with_concurrent_activate(serializer_self, *args, **kwargs):
            result = original_is_valid(serializer_self, *args, **kwargs)
            if not triggered["done"]:
                triggered["done"] = True
                activate_policy(policy_b.pk)
            return result

        with patch.object(PricingPolicySerializer, "is_valid", autospec=True, side_effect=is_valid_with_concurrent_activate):
            res = self.client.put(
                f"{self.policy_url}{policy_b.pk}/",
                {"code": "RACE_B1", "name": "Policy B đã sửa", "config": sample_policy_config()},
                format="json",
            )

        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data["is_active"])
        policy_a.refresh_from_db()
        policy_b.refresh_from_db()
        self.assertEqual(policy_b.name, "Policy B đã sửa")
        self.assertTrue(policy_b.is_active)
        self.assertFalse(policy_a.is_active)
        self.assertEqual(PricingPolicy.objects.filter(is_active=True).count(), 1)

    def test_put_active_policy_does_not_raise_integrity_error_after_concurrent_activate(self):
        # A đang active, B inactive. PUT đọc A trước, sau đó B được kích hoạt đồng thời ->
        # PUT không được ghi lại A.is_active=True (sẽ vướng unique constraint one_active_policy).
        self.client.force_authenticate(self.super_admin)
        policy_a = PricingPolicy.objects.create(code="RACE_A2", name="Policy A", config=sample_policy_config(), is_active=True)
        policy_b = PricingPolicy.objects.create(code="RACE_B2", name="Policy B", config=sample_policy_config(), is_active=False)

        original_is_valid = PricingPolicySerializer.is_valid
        triggered = {"done": False}

        def is_valid_with_concurrent_activate(serializer_self, *args, **kwargs):
            result = original_is_valid(serializer_self, *args, **kwargs)
            if not triggered["done"]:
                triggered["done"] = True
                activate_policy(policy_b.pk)
            return result

        with patch.object(PricingPolicySerializer, "is_valid", autospec=True, side_effect=is_valid_with_concurrent_activate):
            res = self.client.put(
                f"{self.policy_url}{policy_a.pk}/",
                {"code": "RACE_A2", "name": "Policy A đã sửa", "config": sample_policy_config()},
                format="json",
            )

        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data["is_active"])
        policy_a.refresh_from_db()
        policy_b.refresh_from_db()
        self.assertEqual(policy_a.name, "Policy A đã sửa")
        self.assertFalse(policy_a.is_active)
        self.assertTrue(policy_b.is_active)
        self.assertEqual(PricingPolicy.objects.filter(is_active=True).count(), 1)

    def test_admin_save_model_preserves_is_active_when_saving_stale_instance(self):
        # Django Admin mở form sửa instance cũ rồi lưu sau khi kích hoạt policy khác -> không ghi đè is_active.
        request = RequestFactory().post("/admin/pricing/pricingpolicy/")
        request.user = self.super_admin
        policy_admin = PricingPolicyAdmin(PricingPolicy, AdminSite())

        policy_a = PricingPolicy.objects.create(code="ADM_A", name="Admin A", config=sample_policy_config(), is_active=True)
        policy_b = PricingPolicy.objects.create(code="ADM_B", name="Admin B", config=sample_policy_config(), is_active=False)

        stale_a = PricingPolicy.objects.get(pk=policy_a.pk)
        stale_b = PricingPolicy.objects.get(pk=policy_b.pk)

        # Kích hoạt B sau khi Admin đã nạp bản cũ của cả A và B.
        activate_policy(policy_b.pk)

        # Lưu bản cũ của B (đang giữ is_active=False trong RAM) -> B vẫn phải active.
        stale_b.name = "Admin B mới"
        policy_admin.save_model(request, stale_b, form=None, change=True)
        policy_b.refresh_from_db()
        self.assertEqual(policy_b.name, "Admin B mới")
        self.assertTrue(policy_b.is_active)
        self.assertTrue(stale_b.is_active)

        # Lưu bản cũ của A (đang giữ is_active=True trong RAM) -> không lỗi one_active_policy và A vẫn inactive.
        stale_a.name = "Admin A mới"
        policy_admin.save_model(request, stale_a, form=None, change=True)
        policy_a.refresh_from_db()
        policy_b.refresh_from_db()
        self.assertEqual(policy_a.name, "Admin A mới")
        self.assertFalse(policy_a.is_active)
        self.assertFalse(stale_a.is_active)
        self.assertTrue(policy_b.is_active)
