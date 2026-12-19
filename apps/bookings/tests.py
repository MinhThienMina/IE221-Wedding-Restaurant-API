from datetime import date, timedelta
from django.test import SimpleTestCase
from django.utils import timezone
from rest_framework.test import APITestCase
from apps.bookings.engine.recommendation import RecommendationEngine
from apps.bookings.exceptions import InvalidRecommendationInputError
from apps.bookings.models import Booking
from apps.catalog.models import ExtraService, Hall, MenuPackage
from apps.payments.models import Payment
from apps.pricing.models import PricingPolicy, Promotion
from apps.users.models import User


class ExtensionTests(APITestCase):
    def setUp(self):
        self.customer = User.objects.create_user("customer","c@test.org",phone="09")
        self.manager = User.objects.create_user("manager","m@test.org",phone="09",role="MANAGER")
        self.other = User.objects.create_user("other","o@test.org",phone="09")
        self.day = timezone.localdate() + timedelta(days=60)
        policy = {"weekend_rate":"0","weekend_weekdays":[5,6],"shift_rates":{"LUNCH":"0","DINNER":"0.10"},
                  "holiday_dates":[],"holiday_rate":"0","deposit_rate":"0.30"}
        active = PricingPolicy.objects.create(code="A",name="A",config=policy,is_active=True)
        hall = Hall.objects.create(code="A",name="Sen",min_tables=1,max_tables=20)
        menu = MenuPackage.objects.create(code="A",name="A",price_config={"base_price_per_table":100,"tiers":[]})
        self.b = Booking.objects.create(code="B",customer=self.customer,hall=hall,menu_package=menu,
            pricing_policy=active,event_date=self.day,shift="LUNCH",table_count=1,menu_unit_price=100,
            menu_subtotal=100,service_subtotal=0,surcharge_amount=0,discount_amount=0,total_amount=100,
            deposit_required=30,pricing_snapshot={"policy":policy},hold_expires_at=timezone.now()+timedelta(hours=1))
        self.client.force_authenticate(self.customer)
        self.url = f"/api/v1/bookings/{self.b.pk}/"

    def test_calendar_and_change(self):
        listing = self.client.get("/api/v1/bookings/?page=1&status=HOLD")
        self.assertEqual(listing.data["count"],1)
        payload = {"event_date":self.day,"shift":"DINNER"}
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.post(self.url+"reschedule/",payload).status_code,404)
        self.client.force_authenticate(self.customer)
        self.assertEqual(self.client.post(self.url+"reschedule/",payload).data["total_amount"],110)
        self.client.force_authenticate(self.manager)
        res = self.client.get("/api/v1/manager/calendar/",{"month":self.day.strftime("%Y-%m")})
        self.assertEqual([x["id"] for x in res.data],[self.b.pk])
        expiry = self.b.hold_expires_at
        url = f"/api/v1/manager/bookings/{self.b.pk}/extend-hold/"
        self.assertEqual(self.client.post(url,{"minutes":10}).status_code,200)
        self.b.refresh_from_db()
        self.assertEqual(self.b.hold_expires_at,expiry+timedelta(minutes=10))

    def test_summary_filter_and_revenue(self):
        for kind, amount, state in [("DEPOSIT",30,"SUCCESS"),("REFUND",10,"SUCCESS"),("FINAL",100,"FAILED")]:
            Payment.objects.create(booking=self.b,recorded_by=self.manager,payment_type=kind,amount=amount,
                original_payment=Payment.objects.get(payment_type="DEPOSIT") if kind == "REFUND" else None,
                method="CASH",status=state,idempotency_key=kind,paid_at=timezone.now())
        self.assertEqual(self.client.get(self.url+"payments/summary/").data,
                         {"collected":30,"refunded":10,"net":20,"remaining":80})
        payments = self.client.get(self.url+"payments/?payment_type=FINAL&status=FAILED").json()
        self.assertEqual(len(payments), 1)
        self.assertTrue(payments[0]["paid_at"].endswith("+07:00"))
        self.assertEqual(self.client.get("/api/v1/manager/revenue/").status_code,403)
        self.client.force_authenticate(self.manager)
        for period in ("day","month"):
            self.assertEqual(self.client.get("/api/v1/manager/revenue/",{"period":period}).data[0]["net"],20)

    def test_policy_and_catalog(self):
        self.assertEqual(self.client.get("/api/v1/pricing/policies/active/").data["code"],"A")
        Promotion.objects.create(code="SALE",name="S",start_date=self.day,end_date=self.day,
                                 rules={"discount_type":"FIXED","value":20})
        result=self.client.post("/api/v1/pricing/promotions/check/",{"code":"SALE","event_date":self.day,"subtotal":100,"table_count":5})
        self.assertEqual(result.data,{"valid":True,"discount_amount":20})
        self.assertEqual(self.client.get("/api/v1/halls/?tables=21").data,[])
        self.assertEqual(len(self.client.get("/api/v1/halls/?search=sen&tables=20").data),1)
        MenuPackage.objects.create(code="B",name="B",price_config={"base_price_per_table":9,"tiers":[]})
        self.assertEqual([x["code"] for x in self.client.get("/api/v1/menu-packages/?ordering=price").data],["B","A"])

    def test_occupied_slot_response(self):
        other = Booking.objects.get(pk=self.b.pk)
        other.pk = None
        other.code = "DINNER"
        other.shift = "DINNER"
        other.save()
        response = self.client.post(self.url + "reschedule/", {"event_date": self.day, "shift": "DINNER"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"code": "slot_conflict", "detail": "Sảnh đã có tiệc trong ca này."})

    def test_cannot_reschedule_past_deposited_event(self):
        past = timezone.localdate() - timedelta(days=1)
        Booking.objects.filter(pk=self.b.pk).update(event_date=past, status="DEPOSITED")
        response = self.client.post(self.url + "reschedule/", {"event_date": self.day, "shift": "DINNER"})
        self.assertEqual(response.status_code, 400)
        self.b.refresh_from_db()
        self.assertEqual(self.b.event_date, past)


class RecommendationEngineUnitTests(SimpleTestCase):
    def setUp(self):
        self.policy = {
            "weekend_rate": "0.10",
            "weekend_weekdays": [5, 6],
            "shift_rates": {"LUNCH": "0", "DINNER": "0.05"},
            "holiday_dates": ["2027-04-30"],
            "holiday_rate": "0.15",
            "deposit_rate": "0.30",
            "hold_hours": 24,
            "refund_rules": [{"min_days_before": 0, "refund_rate": "0"}],
        }
        self.halls = [
            {"id": 1, "code": "S01", "name": "Sảnh Sen", "min_tables": 10, "max_tables": 30, "is_active": True},
            {"id": 2, "code": "S02", "name": "Sảnh Nhỏ", "min_tables": 5, "max_tables": 15, "is_active": True},
        ]
        self.menus = [
            {
                "id": 1,
                "code": "M01",
                "name": "Gói Tiêu Chuẩn",
                "price_config": {"base_price_per_table": 3000000, "tiers": []},
                "is_active": True,
            },
            {
                "id": 2,
                "code": "M02",
                "name": "Gói Cao Cấp",
                "price_config": {
                    "base_price_per_table": 4000000,
                    "tiers": [{"min_tables": 20, "price_per_table": 3800000}],
                },
                "is_active": True,
            },
            {
                "id": 3,
                "code": "M03",
                "name": "Gói Hoàng Gia",
                "price_config": {"base_price_per_table": 5500000, "tiers": []},
                "is_active": True,
            },
        ]
        self.promotions = [
            {
                "id": 1,
                "code": "GIAM2TR",
                "name": "Giảm cố định 2 triệu",
                "start_date": "2027-01-01",
                "end_date": "2027-12-31",
                "rules": {"discount_type": "FIXED", "value": 2000000, "min_tables": 10},
                "is_active": True,
            },
            {
                "id": 2,
                "code": "GIAM10PT",
                "name": "Giảm 10% tối đa 5 triệu",
                "start_date": "2027-01-01",
                "end_date": "2027-12-31",
                "rules": {"discount_type": "PERCENT", "value": "0.10", "max_discount": 5000000, "min_tables": 20},
                "is_active": True,
            },
        ]

    def test_best_value_vs_lowest_cost_polymorphism(self):
        # 2027-03-10 là Thứ 4 (không phụ thu ngày), ca trưa (0% phụ thu ca).
        # Sảnh Nhỏ (max 15) bị loại; Gói Hoàng Gia (110tr - 5tr = 105tr) vượt ngân sách 80tr.
        # Gói Cao Cấp: 20 * 3.8tr = 76tr - 5tr (GIAM10PT) = 71tr.
        # Gói Tiêu Chuẩn: 20 * 3tr = 60tr - 5tr (GIAM10PT) = 55tr.
        best_value = RecommendationEngine.recommend(
            halls=self.halls,
            menu_packages=self.menus,
            services=[],
            table_count=20,
            event_date=date(2027, 3, 10),
            shift="LUNCH",
            budget=80000000,
            policy=self.policy,
            promotions=self.promotions,
            strategy="BEST_VALUE",
            limit=3,
        )
        self.assertEqual(len(best_value), 2)
        self.assertEqual([item["menu_package"]["code"] for item in best_value], ["M02", "M01"])
        self.assertEqual(best_value[0]["rank"], 1)
        self.assertEqual(best_value[0]["promotion"]["code"], "GIAM10PT")
        self.assertEqual(best_value[0]["total_amount"], 71000000)
        self.assertEqual(best_value[0]["budget_remaining"], 9000000)

        lowest_cost = RecommendationEngine.recommend(
            halls=self.halls,
            menu_packages=self.menus,
            services=[],
            table_count=20,
            event_date=date(2027, 3, 10),
            shift="LUNCH",
            budget=80000000,
            policy=self.policy,
            promotions=self.promotions,
            strategy="LOWEST_COST",
            limit=3,
        )
        self.assertEqual([item["menu_package"]["code"] for item in lowest_cost], ["M01", "M02"])
        self.assertEqual(lowest_cost[0]["total_amount"], 55000000)

    def test_invalid_inputs_raise_custom_exception(self):
        with self.assertRaises(InvalidRecommendationInputError):
            RecommendationEngine.recommend(
                halls=self.halls,
                menu_packages=self.menus,
                services=[],
                table_count=20,
                event_date=date(2027, 3, 10),
                shift="LUNCH",
                budget=80000000,
                policy=self.policy,
                strategy="UNKNOWN",
            )
        with self.assertRaises(InvalidRecommendationInputError):
            RecommendationEngine.recommend(
                halls=self.halls,
                menu_packages=self.menus,
                services=[],
                table_count=20,
                event_date=date(2027, 3, 10),
                shift="LUNCH",
                budget=0,
                policy=self.policy,
            )

    def test_skips_zero_deposit_promotion_and_picks_next_valid_promotion(self):
        # Gói M01 cho 20 bàn = 60tr. Mã giảm 100% (tổng=0, cọc=0) và mã làm tổng=1đ (cọc làm tròn=0)
        # phải bị bỏ qua để tiếp tục chọn mã hợp lệ GIAM2TR (giảm 2tr, cọc > 0).
        promotions = [
            {
                "id": 10,
                "code": "FREE100",
                "name": "Giảm 100%",
                "start_date": "2027-01-01",
                "end_date": "2027-12-31",
                "rules": {"discount_type": "PERCENT", "value": "1.00"},
                "is_active": True,
            },
            {
                "id": 11,
                "code": "CON1DONG",
                "name": "Giảm còn 1 đồng khiến cọc về 0",
                "start_date": "2027-01-01",
                "end_date": "2027-12-31",
                "rules": {"discount_type": "FIXED", "value": 59999999},
                "is_active": True,
            },
            self.promotions[0],  # GIAM2TR
        ]
        results = RecommendationEngine.recommend(
            halls=[self.halls[0]],
            menu_packages=[self.menus[0]],
            services=[],
            table_count=20,
            event_date=date(2027, 3, 10),
            shift="LUNCH",
            budget=80000000,
            policy=self.policy,
            promotions=promotions,
            strategy="BEST_VALUE",
            limit=3,
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["promotion"]["code"], "GIAM2TR")
        self.assertEqual(results[0]["total_amount"], 58000000)
        self.assertGreater(results[0]["deposit_required"], 0)

        # Nếu chỉ có mã làm tiền cọc về 0 thì vẫn giữ phương án gốc không áp mã (nếu vừa ngân sách).
        fallback = RecommendationEngine.recommend(
            halls=[self.halls[0]],
            menu_packages=[self.menus[0]],
            services=[],
            table_count=20,
            event_date=date(2027, 3, 10),
            shift="LUNCH",
            budget=80000000,
            policy=self.policy,
            promotions=promotions[:2],
            strategy="BEST_VALUE",
            limit=3,
        )
        self.assertEqual(len(fallback), 1)
        self.assertIsNone(fallback[0]["promotion"])
        self.assertEqual(fallback[0]["total_amount"], 60000000)
        self.assertEqual(fallback[0]["deposit_required"], 18000000)

    def test_integer_upper_bounds_match_postgres_and_booking_quote(self):
        # Vượt giới hạn PositiveIntegerField (table_count) hoặc PositiveBigIntegerField (budget) đều báo lỗi rõ ràng.
        with self.assertRaises(InvalidRecommendationInputError):
            RecommendationEngine.recommend(
                halls=self.halls,
                menu_packages=self.menus,
                services=[],
                table_count=2**31,
                event_date=date(2027, 3, 10),
                shift="LUNCH",
                budget=80000000,
                policy=self.policy,
            )
        with self.assertRaises(InvalidRecommendationInputError):
            RecommendationEngine.recommend(
                halls=self.halls,
                menu_packages=self.menus,
                services=[],
                table_count=20,
                event_date=date(2027, 3, 10),
                shift="LUNCH",
                budget=2**63,
                policy=self.policy,
            )
        # Phương án có subtotal vượt 2^63 - 1 phải bị loại để không lỗi khi chuyển sang quote/tạo đơn.
        huge_service = [
            {"service_id": 99, "name": "Dịch vụ quá ngưỡng", "unit": "UNIT", "unit_price": 10**12, "quantity": 2**31 - 1}
        ]
        overflow_results = RecommendationEngine.recommend(
            halls=[self.halls[0]],
            menu_packages=[self.menus[0]],
            services=huge_service,
            table_count=20,
            event_date=date(2027, 3, 10),
            shift="LUNCH",
            budget=2**63 - 1,
            policy=self.policy,
            promotions=[],
        )
        self.assertEqual(overflow_results, [])


class BookingRecommendationAPITests(APITestCase):
    def setUp(self):
        self.url = "/api/v1/bookings/recommend/"
        self.customer = User.objects.create_user("khach_rec", "khach_rec@test.org", phone="0901234567")
        # Chọn 1 ngày Thứ 7 trong tương lai để kiểm thử phụ thu cuối tuần và gợi ý ca/ngày lân cận.
        base_day = timezone.localdate() + timedelta(days=40)
        days_until_saturday = (5 - base_day.weekday()) % 7
        self.saturday = base_day + timedelta(days=days_until_saturday)
        self.wednesday = self.saturday - timedelta(days=3)

        self.policy_config = {
            "weekend_rate": "0.10",
            "weekend_weekdays": [5, 6],
            "shift_rates": {"LUNCH": "0", "DINNER": "0.10"},
            "holiday_dates": [],
            "holiday_rate": "0.15",
            "deposit_rate": "0.30",
            "hold_hours": 24,
            "refund_rules": [{"min_days_before": 0, "refund_rate": "0"}],
        }
        self.policy = PricingPolicy.objects.create(
            code="POL_REC",
            name="Chính sách chuẩn",
            config=self.policy_config,
            is_active=True,
        )
        self.hall_a = Hall.objects.create(code="S01", name="Sảnh Hoa Sen", min_tables=10, max_tables=40)
        self.hall_b = Hall.objects.create(code="S02", name="Sảnh Ngọc Lan", min_tables=15, max_tables=50)
        self.menu_std = MenuPackage.objects.create(
            code="M01",
            name="Gói Sen Việt",
            dishes=["Gỏi ngó sen", "Gà hấp lá chanh"],
            price_config={"base_price_per_table": 3000000, "tiers": []},
        )
        self.menu_vip = MenuPackage.objects.create(
            code="M02",
            name="Gói Hoàng Gia",
            dishes=["Tôm hùm nướng phô mai", "Bào ngư sốt dầu hào"],
            price_config={"base_price_per_table": 4000000, "tiers": []},
        )
        self.mc_service = ExtraService.objects.create(
            code="DV01",
            name="MC dẫn chương trình",
            unit="PACKAGE",
            price_config={"unit_price": 2000000},
        )
        self.promo_small = Promotion.objects.create(
            code="UUDAI1TR",
            name="Giảm 1 triệu",
            start_date=self.wednesday - timedelta(days=10),
            end_date=self.saturday + timedelta(days=30),
            rules={"discount_type": "FIXED", "value": 1000000},
        )
        self.promo_big = Promotion.objects.create(
            code="UUDAI10PT",
            name="Giảm 10% tối đa 5 triệu",
            start_date=self.wednesday - timedelta(days=10),
            end_date=self.saturday + timedelta(days=30),
            rules={"discount_type": "PERCENT", "value": "0.10", "max_discount": 5000000, "min_tables": 20},
        )

    def _create_booking(self, code, hall, event_date, shift, status, hold_delta_hours=1):
        return Booking.objects.create(
            code=code,
            customer=self.customer,
            hall=hall,
            menu_package=self.menu_std,
            pricing_policy=self.policy,
            event_date=event_date,
            shift=shift,
            table_count=20,
            contact_name="Nguyễn Lan",
            contact_phone="0901234567",
            status=status,
            hold_expires_at=timezone.now() + timedelta(hours=hold_delta_hours),
            menu_unit_price=3000000,
            menu_subtotal=60000000,
            service_subtotal=0,
            surcharge_amount=0,
            discount_amount=0,
            total_amount=60000000,
            deposit_required=18000000,
            pricing_snapshot={"policy": self.policy_config},
        )

    def test_guest_recommendation_skips_occupied_and_keeps_expired_hold(self):
        # Sảnh Hoa Sen đang DEPOSITED -> bị bỏ qua.
        self._create_booking("BK_BUSY", self.hall_a, self.wednesday, "LUNCH", "DEPOSITED")
        # Sảnh Ngọc Lan chỉ có HOLD đã hết hạn -> vẫn được xem là trống và đưa vào gợi ý.
        self._create_booking("BK_EXPIRED", self.hall_b, self.wednesday, "LUNCH", "HOLD", hold_delta_hours=-2)

        response = self.client.post(
            self.url,
            {
                "event_date": self.wednesday.isoformat(),
                "shift": "LUNCH",
                "table_count": 20,
                "budget": 80000000,
                "services": [{"service_id": self.mc_service.id, "quantity": 1}],
                "strategy": "BEST_VALUE",
                "limit": 3,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["alternative_slots"], [])
        self.assertEqual(len(data["recommendations"]), 2)
        # Chỉ gợi ý Sảnh Ngọc Lan (S02), ưu tiên Gói Hoàng Gia (80tr + 2tr DV - 5tr KM = 77tr <= 80tr).
        top = data["recommendations"][0]
        self.assertEqual(top["hall"]["code"], "S02")
        self.assertEqual(top["menu_package"]["code"], "M02")
        self.assertEqual(top["promotion"]["code"], "UUDAI10PT")
        self.assertEqual(top["total_amount"], 77000000)
        self.assertEqual(top["budget_remaining"], 3000000)

    def test_alternative_slots_when_weekend_dinner_exceeds_budget(self):
        # Thứ 7 ca tối có phụ thu 20%: gói rẻ nhất = 60tr + 12tr - 5tr = 67tr > ngân sách 62tr.
        # Hệ thống phải tự gợi ý Thứ 7 ca trưa (phụ thu 10%: 60tr + 6tr - 5tr = 61tr <= 62tr) hoặc ngày thường lân cận.
        response = self.client.post(
            self.url,
            {
                "event_date": self.saturday.isoformat(),
                "shift": "DINNER",
                "table_count": 20,
                "budget": 62000000,
                "strategy": "LOWEST_COST",
                "limit": 3,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["recommendations"], [])
        self.assertGreaterEqual(len(data["alternative_slots"]), 1)
        first_alt = data["alternative_slots"][0]
        self.assertEqual(first_alt["event_date"], self.saturday.isoformat())
        self.assertEqual(first_alt["shift"], "LUNCH")
        self.assertEqual(first_alt["total_amount"], 61000000)
        self.assertEqual(first_alt["budget_remaining"], 1000000)

    def test_validation_errors_on_bad_services_past_date_or_missing_policy(self):
        # Trùng service_id
        dup = self.client.post(
            self.url,
            {
                "event_date": self.wednesday.isoformat(),
                "shift": "LUNCH",
                "table_count": 20,
                "budget": 80000000,
                "services": [
                    {"service_id": self.mc_service.id, "quantity": 1},
                    {"service_id": self.mc_service.id, "quantity": 2},
                ],
            },
            format="json",
        )
        self.assertEqual(dup.status_code, 400)

        # Ngày trong quá khứ
        past = self.client.post(
            self.url,
            {
                "event_date": (timezone.localdate() - timedelta(days=1)).isoformat(),
                "shift": "LUNCH",
                "table_count": 20,
                "budget": 80000000,
            },
            format="json",
        )
        self.assertEqual(past.status_code, 400)

        # Chưa có chính sách giá đang kích hoạt
        PricingPolicy.objects.update(is_active=False)
        no_policy = self.client.post(
            self.url,
            {
                "event_date": self.wednesday.isoformat(),
                "shift": "LUNCH",
                "table_count": 20,
                "budget": 80000000,
            },
            format="json",
        )
        self.assertEqual(no_policy.status_code, 400)

    def test_skips_zero_deposit_promotion_via_api(self):
        # Mã giảm 100% khiến tiền cọc về 0đ; API phải bỏ qua mã này
        # và tiếp tục chọn mã hợp lệ UUDAI10PT (giảm 5tr, tổng 55tr, cọc 16.5tr).
        Promotion.objects.create(
            code="ZERO_DEP",
            name="Giảm toàn bộ tiền cọc về 0",
            start_date=self.wednesday - timedelta(days=10),
            end_date=self.saturday + timedelta(days=30),
            rules={"discount_type": "PERCENT", "value": "1.00"},
        )
        response = self.client.post(
            self.url,
            {
                "event_date": self.wednesday.isoformat(),
                "shift": "LUNCH",
                "table_count": 20,
                "budget": 60000000,
                "strategy": "LOWEST_COST",
                "limit": 3,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertGreaterEqual(len(data["recommendations"]), 1)
        top = data["recommendations"][0]
        self.assertEqual(top["menu_package"]["code"], "M01")
        self.assertEqual(top["promotion"]["code"], "UUDAI10PT")
        self.assertEqual(top["total_amount"], 55000000)
        self.assertGreater(top["deposit_required"], 0)

    def test_alternative_slots_at_max_date_9999_12_31_does_not_500(self):
        # Ngày biên 9999-12-31 (Thứ 6): ca DINNER phụ thu 10% (66tr > ngân sách 61tr) nên kích hoạt
        # tìm ca/ngày thay thế ±3 ngày. Các ngày vượt quá 9999-12-31 phải bị bỏ qua, không trả HTTP 500.
        response = self.client.post(
            self.url,
            {
                "event_date": "9999-12-31",
                "shift": "DINNER",
                "table_count": 20,
                "budget": 61000000,
                "strategy": "LOWEST_COST",
                "limit": 3,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["recommendations"], [])
        self.assertEqual(len(data["alternative_slots"]), 3)
        self.assertEqual(data["alternative_slots"][0]["event_date"], "9999-12-31")
        self.assertEqual(data["alternative_slots"][0]["shift"], "LUNCH")
        self.assertEqual(data["alternative_slots"][1]["event_date"], "9999-12-30")
        self.assertEqual(data["alternative_slots"][2]["event_date"], "9999-12-29")

    def test_postgres_integer_upper_bounds_on_recommend_api(self):
        # Đúng tình huống biên đồng nhất với PostgreSQL và API quote của PR #14:
        # quantity > 2^31 - 1, table_count > 2^31 - 1, service_id > 2^63 - 1, budget > 2^63 - 1 đều trả 400.
        cheap_service = ExtraService.objects.create(
            code="DV_CHEAP",
            name="Phụ kiện 1 đồng",
            unit="UNIT",
            price_config={"unit_price": 1},
        )
        cheap_menu = MenuPackage.objects.create(
            code="M_CHEAP",
            name="Gói thử biên",
            dishes=["Món thử"],
            price_config={"base_price_per_table": 100, "tiers": []},
        )
        small_hall = Hall.objects.create(code="S_SMALL", name="Sảnh Biên", min_tables=1, max_tables=50)

        # 1. quantity = 2^31 (2147483648) -> vượt PositiveIntegerField -> phải trả 400.
        res_qty_overflow = self.client.post(
            self.url,
            {
                "event_date": self.wednesday.isoformat(),
                "shift": "LUNCH",
                "table_count": 1,
                "budget": 3000000000,
                "services": [{"service_id": cheap_service.id, "quantity": 2**31}],
            },
            format="json",
        )
        self.assertEqual(res_qty_overflow.status_code, 400)
        self.assertIn("services", res_qty_overflow.data)

        # 2. quantity = 2^31 - 1 (2147483647) -> đúng biên trên hợp lệ -> trả 200 và dùng được cho quote.
        res_qty_max = self.client.post(
            self.url,
            {
                "event_date": self.wednesday.isoformat(),
                "shift": "LUNCH",
                "table_count": 1,
                "budget": 3000000000,
                "services": [{"service_id": cheap_service.id, "quantity": 2**31 - 1}],
                "strategy": "LOWEST_COST",
            },
            format="json",
        )
        self.assertEqual(res_qty_max.status_code, 200)
        top = res_qty_max.json()["recommendations"][0]
        self.assertEqual(top["hall"]["id"], small_hall.id)
        self.assertEqual(top["menu_package"]["id"], cheap_menu.id)
        self.assertEqual(top["service_subtotal"], 2**31 - 1)

        # 3. table_count = 2^31 -> vượt PositiveIntegerField -> phải trả 400 (không 500 DataError).
        res_tables_overflow = self.client.post(
            self.url,
            {
                "event_date": self.wednesday.isoformat(),
                "shift": "LUNCH",
                "table_count": 2**31,
                "budget": 80000000,
            },
            format="json",
        )
        self.assertEqual(res_tables_overflow.status_code, 400)
        self.assertIn("table_count", res_tables_overflow.data)

        # 4. service_id = 2^63 -> vượt BigAutoField (bigint) -> phải trả 400 (không 500 DataError).
        res_service_id_overflow = self.client.post(
            self.url,
            {
                "event_date": self.wednesday.isoformat(),
                "shift": "LUNCH",
                "table_count": 20,
                "budget": 80000000,
                "services": [{"service_id": 2**63, "quantity": 1}],
            },
            format="json",
        )
        self.assertEqual(res_service_id_overflow.status_code, 400)
        self.assertIn("services", res_service_id_overflow.data)

        # 5. budget = 2^63 -> vượt PositiveBigIntegerField (bigint) -> phải trả 400.
        res_budget_overflow = self.client.post(
            self.url,
            {
                "event_date": self.wednesday.isoformat(),
                "shift": "LUNCH",
                "table_count": 20,
                "budget": 2**63,
            },
            format="json",
        )
        self.assertEqual(res_budget_overflow.status_code, 400)
        self.assertIn("budget", res_budget_overflow.data)
