import json
from datetime import timedelta
from io import StringIO
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bookings.management.commands.seed_data import DEMO_PASSWORD
from apps.bookings.models import Booking
from apps.catalog.models import ExtraService, Hall, MenuPackage
from apps.payments.models import Payment
from apps.pricing.models import PricingPolicy, Promotion

User = get_user_model()


class SeedDataAndDocsTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def _login(self, username: str) -> str:
        res = self.client.post(
            "/api/v1/auth/token/",
            {"username": username, "password": DEMO_PASSWORD},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)
        return res.data["access"]

    def _auth(self, token: str) -> dict:
        return {"HTTP_AUTHORIZATION": f"Bearer {token}"}

    def test_seed_data_is_idempotent_and_complete(self):
        out1 = StringIO()
        call_command("seed_data", stdout=out1)
        self.assertIn("Đã khởi tạo dữ liệu mẫu thành công", out1.getvalue())

        # Chạy lần 2 phải idempotent hoàn toàn, không lỗi trùng khóa hay tăng số lượng bản ghi.
        out2 = StringIO()
        call_command("seed_data", stdout=out2)

        self.assertEqual(User.objects.filter(username__in=["admin", "quanly", "khach1", "khach2"]).count(), 4)
        self.assertEqual(User.objects.get(username="admin").role, User.Role.SUPER_ADMIN)
        self.assertEqual(User.objects.get(username="quanly").role, User.Role.MANAGER)
        self.assertTrue(User.objects.get(username="quanly").groups.filter(name="Manager").exists())
        self.assertEqual(User.objects.get(username="khach1").role, User.Role.CUSTOMER)
        self.assertEqual(User.objects.get(username="khach2").role, User.Role.CUSTOMER)

        self.assertEqual(Hall.objects.count(), 6)
        self.assertEqual(MenuPackage.objects.count(), 5)
        self.assertEqual(ExtraService.objects.count(), 8)
        self.assertEqual(
            set(ExtraService.objects.values_list("unit", flat=True)),
            {ExtraService.Unit.PACKAGE, ExtraService.Unit.HOUR, ExtraService.Unit.UNIT},
        )

        self.assertEqual(PricingPolicy.objects.count(), 2)
        self.assertEqual(PricingPolicy.objects.filter(is_active=True).count(), 1)
        self.assertEqual(PricingPolicy.objects.get(is_active=True).code, "POL-2026-STD")

        self.assertEqual(Promotion.objects.count(), 3)
        self.assertEqual(Booking.objects.count(), 5)
        self.assertEqual(
            set(Booking.objects.values_list("status", flat=True)),
            {"HOLD", "DEPOSITED", "CONFIRMED", "COMPLETED", "CANCELLED"},
        )
        self.assertEqual(Payment.objects.count(), 6)

        # Xác nhận manager/revenue/ và manager/calendar/ có dữ liệu ngay sau seed_data.
        manager_token = self._login("quanly")
        rev_res = self.client.get("/api/v1/manager/revenue/?period=month", **self._auth(manager_token))
        self.assertEqual(rev_res.status_code, 200)
        self.assertTrue(len(rev_res.data) >= 1)

        sample_future = Booking.objects.get(code="BK-SEED-0002")
        month_str = sample_future.event_date.strftime("%Y-%m")
        cal_res = self.client.get(f"/api/v1/manager/calendar/?month={month_str}", **self._auth(manager_token))
        self.assertEqual(cal_res.status_code, 200)
        self.assertTrue(any(item["code"] == "BK-SEED-0002" for item in cal_res.data))

    def test_swagger_docs_and_openapi_schema_are_public(self):
        schema_res = self.client.get("/api/schema/")
        self.assertEqual(schema_res.status_code, 200)
        content = schema_res.content.decode("utf-8")
        for path in [
            "/api/v1/auth/token/",
            "/api/v1/halls/",
            "/api/v1/availability/",
            "/api/v1/bookings/quote/",
            "/api/v1/bookings/",
            "/api/v1/manager/bookings/{id}/deposit/",
            "/api/v1/manager/bookings/{id}/settle/",
            "/api/v1/manager/bookings/{id}/refund/",
            "/api/v1/manager/calendar/",
            "/api/v1/manager/revenue/",
            "/api/v1/admin/pricing-policies/{id}/activate/",
            "/api/v1/admin/promotions/",
        ]:
            self.assertIn(path, content)

        docs_res = self.client.get("/api/docs/")
        self.assertEqual(docs_res.status_code, 200)
        docs_html = docs_res.content.decode("utf-8")
        self.assertIn("swagger-ui", docs_html.lower())
        self.assertIn("/api/schema/", docs_html)

    def test_postman_artifacts_and_e2e_demo_scenario(self):
        postman_dir = Path(settings.BASE_DIR) / "postman"
        collection_path = postman_dir / "IE221_Wedding_Restaurant.postman_collection.json"
        env_path = postman_dir / "local.postman_environment.json"

        self.assertTrue(collection_path.exists())
        self.assertTrue(env_path.exists())

        collection = json.loads(collection_path.read_text(encoding="utf-8"))
        env = json.loads(env_path.read_text(encoding="utf-8"))

        self.assertEqual(len(collection["item"]), 5)
        self.assertTrue(any(v["key"] == "base_url" for v in env["values"]))

        all_requests = [req for folder in collection["item"] for req in folder["item"]]
        self.assertGreaterEqual(len(all_requests), 30)
        for req in all_requests:
            test_events = [ev for ev in req.get("event", []) if ev["listen"] == "test"]
            self.assertTrue(test_events, f"Thiếu pm.test ở request: {req['name']}")
            script_text = "\n".join(test_events[0]["script"]["exec"])
            self.assertIn("pm.test(", script_text)

        raw_collection = collection_path.read_text(encoding="utf-8")
        self.assertIn("{{$guid}}", raw_collection)

        # Chạy trọn vẹn kịch bản E2E 5 thư mục trên dữ liệu seed_data.
        call_command("seed_data", stdout=StringIO())

        # 1. Auth & Phân quyền
        reg_res = self.client.post(
            "/api/v1/auth/register/",
            {
                "username": "khach_e2e_demo",
                "password": DEMO_PASSWORD,
                "email": "khach_e2e_demo@nhahangtieccuoi.vn",
                "phone": "0909888777",
            },
            format="json",
        )
        self.assertEqual(reg_res.status_code, 201)
        demo_user_id = reg_res.data["id"]

        customer_token = self._login("khach1")
        manager_token = self._login("quanly")
        admin_token = self._login("admin")

        self.assertEqual(self.client.get("/api/v1/admin/users/").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/admin/users/", **self._auth(customer_token)).status_code, 403)

        role_res = self.client.patch(
            f"/api/v1/admin/users/{demo_user_id}/",
            {"role": "MANAGER"},
            format="json",
            **self._auth(admin_token),
        )
        self.assertEqual(role_res.status_code, 200)
        self.assertEqual(role_res.data["role"], "MANAGER")

        # 2. Danh mục & Lịch trống
        today = timezone.localdate()
        happy_date = (today + timedelta(days=70)).isoformat()
        cancel_date = (today + timedelta(days=71)).isoformat()
        resch_date = (today + timedelta(days=72)).isoformat()
        resch_new_date = (today + timedelta(days=73)).isoformat()

        halls = self.client.get("/api/v1/halls/?tables=30").data
        menus = self.client.get("/api/v1/menu-packages/?ordering=price").data
        services = self.client.get("/api/v1/extra-services/").data
        hall_id = halls[0]["id"]
        menu_id = menus[0]["id"]
        svc1_id, svc2_id = services[0]["id"], services[1]["id"]

        avail = self.client.get(f"/api/v1/availability/?event_date={happy_date}&shift=DINNER")
        self.assertEqual(avail.status_code, 200)
        self.assertTrue(any(row["hall_id"] == hall_id and row["available"] for row in avail.data))

        # 3. Happy Path: quote -> HOLD -> PUT -> deposit -> confirm -> settle
        quote_res = self.client.post(
            "/api/v1/bookings/quote/",
            {
                "hall_id": hall_id,
                "event_date": happy_date,
                "shift": "DINNER",
                "table_count": 30,
                "menu_package_id": menu_id,
                "services": [{"service_id": svc1_id, "quantity": 1}],
                "promotion_code": "UUDAI10",
            },
            format="json",
            **self._auth(customer_token),
        )
        self.assertEqual(quote_res.status_code, 200)

        hold_res = self.client.post(
            "/api/v1/bookings/",
            {
                "hall_id": hall_id,
                "event_date": happy_date,
                "shift": "DINNER",
                "table_count": 30,
                "menu_package_id": menu_id,
                "services": [{"service_id": svc1_id, "quantity": 1}],
                "promotion_code": "UUDAI10",
                "contact_name": "Trần Thị Lan Anh",
                "contact_phone": "0901000003",
            },
            format="json",
            **self._auth(customer_token),
        )
        self.assertEqual(hold_res.status_code, 201)
        booking_id = hold_res.data["id"]

        put_res = self.client.put(
            f"/api/v1/bookings/{booking_id}/",
            {
                "table_count": 32,
                "services": [
                    {"service_id": svc1_id, "quantity": 1},
                    {"service_id": svc2_id, "quantity": 1},
                ],
                "promotion_code": "UUDAI10",
            },
            format="json",
            **self._auth(customer_token),
        )
        self.assertEqual(put_res.status_code, 200)
        deposit_required = put_res.data["deposit_required"]

        dep_idem = str(uuid4())
        dep_ref = "E2E-DEP-001"
        dep_res = self.client.post(
            f"/api/v1/manager/bookings/{booking_id}/deposit/",
            {
                "amount": deposit_required,
                "method": "BANK_TRANSFER",
                "idempotency_key": dep_idem,
                "reference": dep_ref,
            },
            format="json",
            **self._auth(manager_token),
        )
        self.assertEqual(dep_res.status_code, 201)
        payment_id = dep_res.data["id"]

        confirm_res = self.client.post(
            f"/api/v1/manager/bookings/{booking_id}/confirm/",
            {},
            format="json",
            **self._auth(manager_token),
        )
        self.assertEqual(confirm_res.status_code, 200)
        self.assertEqual(confirm_res.data["status"], "CONFIRMED")

        summary_res = self.client.get(
            f"/api/v1/bookings/{booking_id}/payments/summary/",
            **self._auth(manager_token),
        )
        self.assertEqual(summary_res.status_code, 200)
        remaining = summary_res.data["remaining"]

        settle_res = self.client.post(
            f"/api/v1/manager/bookings/{booking_id}/settle/",
            {"amount": remaining, "method": "BANK_TRANSFER", "idempotency_key": str(uuid4())},
            format="json",
            **self._auth(manager_token),
        )
        self.assertEqual(settle_res.status_code, 201)
        self.assertEqual(settle_res.data["booking_status"], "COMPLETED")

        # 4. Điểm nhấn kỹ thuật: slot_conflict, idempotency replay & 409, cancel & refund, reschedule, calendar, revenue
        conflict_res = self.client.post(
            "/api/v1/bookings/",
            {
                "hall_id": hall_id,
                "event_date": happy_date,
                "shift": "DINNER",
                "table_count": 25,
                "menu_package_id": menu_id,
                "contact_name": "Trần Thị Lan Anh",
                "contact_phone": "0901000003",
            },
            format="json",
            **self._auth(customer_token),
        )
        self.assertEqual(conflict_res.status_code, 400)
        self.assertEqual(conflict_res.data["code"], "slot_conflict")

        replay_res = self.client.post(
            f"/api/v1/manager/bookings/{booking_id}/deposit/",
            {
                "amount": deposit_required,
                "method": "BANK_TRANSFER",
                "idempotency_key": dep_idem,
                "reference": dep_ref,
            },
            format="json",
            **self._auth(manager_token),
        )
        self.assertEqual(replay_res.status_code, 200)
        self.assertEqual(replay_res.data["id"], payment_id)

        idem_conflict = self.client.post(
            f"/api/v1/manager/bookings/{booking_id}/deposit/",
            {
                "amount": deposit_required + 100_000,
                "method": "BANK_TRANSFER",
                "idempotency_key": dep_idem,
                "reference": dep_ref,
            },
            format="json",
            **self._auth(manager_token),
        )
        self.assertEqual(idem_conflict.status_code, 409)
        self.assertEqual(idem_conflict.data["code"], "idempotency_conflict")

        c_hold = self.client.post(
            "/api/v1/bookings/",
            {
                "hall_id": hall_id,
                "event_date": cancel_date,
                "shift": "LUNCH",
                "table_count": 25,
                "menu_package_id": menu_id,
                "contact_name": "Trần Thị Lan Anh",
                "contact_phone": "0901000003",
            },
            format="json",
            **self._auth(customer_token),
        )
        self.assertEqual(c_hold.status_code, 201)
        c_booking_id = c_hold.data["id"]

        c_dep = self.client.post(
            f"/api/v1/manager/bookings/{c_booking_id}/deposit/",
            {"amount": c_hold.data["deposit_required"], "method": "CASH", "idempotency_key": str(uuid4())},
            format="json",
            **self._auth(manager_token),
        )
        self.assertEqual(c_dep.status_code, 201)

        cancel_res = self.client.post(
            f"/api/v1/bookings/{c_booking_id}/cancel/",
            {"reason": "Thay đổi kế hoạch"},
            format="json",
            **self._auth(customer_token),
        )
        self.assertEqual(cancel_res.status_code, 200)
        self.assertGreater(cancel_res.data["refundable_amount"], 0)

        refund_res = self.client.post(
            f"/api/v1/manager/bookings/{c_booking_id}/refund/",
            {
                "original_payment_id": c_dep.data["id"],
                "amount": cancel_res.data["refundable_amount"],
                "method": "BANK_TRANSFER",
                "idempotency_key": str(uuid4()),
            },
            format="json",
            **self._auth(manager_token),
        )
        self.assertEqual(refund_res.status_code, 201)

        over_refund = self.client.post(
            f"/api/v1/manager/bookings/{c_booking_id}/refund/",
            {
                "original_payment_id": c_dep.data["id"],
                "amount": 1_000_000,
                "method": "BANK_TRANSFER",
                "idempotency_key": str(uuid4()),
            },
            format="json",
            **self._auth(manager_token),
        )
        self.assertEqual(over_refund.status_code, 400)

        r_hold = self.client.post(
            "/api/v1/bookings/",
            {
                "hall_id": hall_id,
                "event_date": resch_date,
                "shift": "LUNCH",
                "table_count": 25,
                "menu_package_id": menu_id,
                "contact_name": "Trần Thị Lan Anh",
                "contact_phone": "0901000003",
            },
            format="json",
            **self._auth(customer_token),
        )
        self.assertEqual(r_hold.status_code, 201)
        resch_res = self.client.post(
            f"/api/v1/bookings/{r_hold.data['id']}/reschedule/",
            {"event_date": resch_new_date, "shift": "DINNER"},
            format="json",
            **self._auth(customer_token),
        )
        self.assertEqual(resch_res.status_code, 200)
        self.assertEqual(resch_res.data["event_date"], resch_new_date)

        # 5. Super Admin: Promotion CRUD + Policy activate
        p_create = self.client.post(
            "/api/v1/admin/promotions/",
            {
                "code": "E2EDEMO",
                "name": "Khuyến mãi E2E",
                "start_date": today.isoformat(),
                "end_date": (today + timedelta(days=90)).isoformat(),
                "rules": {
                    "discount_type": "FIXED",
                    "value": 3_000_000,
                    "max_discount": None,
                    "min_tables": 15,
                    "min_subtotal": 50_000_000,
                },
                "is_active": True,
            },
            format="json",
            **self._auth(admin_token),
        )
        self.assertEqual(p_create.status_code, 201)
        promo_id = p_create.data["id"]

        p_put = self.client.put(
            f"/api/v1/admin/promotions/{promo_id}/",
            {
                "code": "E2EDEMO",
                "name": "Khuyến mãi E2E cập nhật",
                "start_date": today.isoformat(),
                "end_date": (today + timedelta(days=90)).isoformat(),
                "rules": {
                    "discount_type": "FIXED",
                    "value": 4_000_000,
                    "max_discount": None,
                    "min_tables": 15,
                    "min_subtotal": 50_000_000,
                },
                "is_active": True,
            },
            format="json",
            **self._auth(admin_token),
        )
        self.assertEqual(p_put.status_code, 200)
        self.assertEqual(p_put.data["rules"]["value"], 4_000_000)

        p_del = self.client.delete(f"/api/v1/admin/promotions/{promo_id}/", **self._auth(admin_token))
        self.assertEqual(p_del.status_code, 204)

        policies = self.client.get("/api/v1/admin/pricing-policies/", **self._auth(admin_token)).data
        active_pol = next(p for p in policies if p["is_active"])
        backup_pol = next(p for p in policies if not p["is_active"])

        act_res = self.client.post(
            f"/api/v1/admin/pricing-policies/{backup_pol['id']}/activate/",
            {},
            format="json",
            **self._auth(admin_token),
        )
        self.assertEqual(act_res.status_code, 200)
        self.assertTrue(act_res.data["is_active"])

        restore_res = self.client.post(
            f"/api/v1/admin/pricing-policies/{active_pol['id']}/activate/",
            {},
            format="json",
            **self._auth(admin_token),
        )
        self.assertEqual(restore_res.status_code, 200)
        self.assertTrue(restore_res.data["is_active"])
