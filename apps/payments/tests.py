from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group
from django.db import close_old_connections, connection
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase

from apps.bookings.models import Booking
from apps.catalog.models import ExtraService, Hall, MenuPackage
from apps.payments.exceptions import PaymentAmountError, PaymentError
from apps.payments.models import Payment
from apps.payments.services.payment import PaymentService
from apps.pricing.models import PricingPolicy
from apps.users.models import User

BOOKINGS_URL = "/api/v1/bookings/"
MANAGER_BOOKINGS_URL = "/api/v1/manager/bookings/"
REVENUE_URL = "/api/v1/manager/revenue/"


class PaymentFixtures:
    """Fixture dùng chung tạo danh mục, chính sách giá và người dùng cho các test thanh toán."""

    def setUp(self):
        super().setUp()
        self.customer = User.objects.create_user("khach_tt", "khach_tt@example.org", "Pass!1234", phone="0901000001")
        self.manager = User.objects.create_user(
            "quanly_tt",
            "quanly_tt@example.org",
            "Pass!1234",
            phone="0901000002",
            role=User.Role.MANAGER,
            is_staff=True,
        )
        self.super_admin = User.objects.create_superuser(
            "admin_tt",
            "admin_tt@example.org",
            "Pass!1234",
            phone="0901000003",
        )
        self.day = timezone.localdate() + timedelta(days=30)
        self.hall = Hall.objects.create(code="P-S01", name="Sảnh Kim Cương", min_tables=1, max_tables=50)
        self.hall_2 = Hall.objects.create(code="P-S02", name="Sảnh Hoàng Gia", min_tables=1, max_tables=50)
        self.menu = MenuPackage.objects.create(
            code="P-M01",
            name="Thực đơn Kim Cương",
            price_config={"base_price_per_table": 1_000_000, "tiers": []},
        )
        self.extra = ExtraService.objects.create(
            code="P-D01",
            name="MC Tiệc Cưới",
            unit=ExtraService.Unit.PACKAGE,
            price_config={"unit_price": 500_000},
        )
        self.policy = PricingPolicy.objects.create(
            code="P-G01",
            name="Chính sách chuẩn",
            is_active=True,
            config={
                "weekend_rate": "0",
                "weekend_weekdays": [5, 6],
                "shift_rates": {"LUNCH": "0", "DINNER": "0.10"},
                "holiday_dates": [],
                "holiday_rate": "0",
                "deposit_rate": "0.30",
                "hold_hours": 24,
                "refund_rules": [
                    {"min_days_before": 14, "refund_rate": "0.80"},
                    {"min_days_before": 7, "refund_rate": "0.50"},
                    {"min_days_before": 0, "refund_rate": "0"},
                ],
            },
        )

    def create_hold_booking(self, hall=None, event_date=None, shift="LUNCH", table_count=10):
        client = APIClient()
        client.force_authenticate(self.customer)
        payload = {
            "hall_id": (hall or self.hall).pk,
            "menu_package_id": self.menu.pk,
            "event_date": (event_date or self.day).isoformat(),
            "shift": shift,
            "table_count": table_count,
            "services": [{"service_id": self.extra.pk, "quantity": 1}],
            "contact_name": "Nguyễn Thị Lan",
            "contact_phone": "0901234567",
        }
        response = client.post(BOOKINGS_URL, payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return Booking.objects.get(pk=response.data["id"])


class PaymentServiceUnitTests(PaymentFixtures, APITestCase):
    """Kiểm thử trực tiếp các hàm chuẩn hóa và kiểm tra đầu vào trong PaymentService."""

    def test_service_validates_invalid_inputs(self):
        booking = self.create_hold_booking()
        with self.assertRaises(PaymentAmountError):
            PaymentService.record_deposit(self.manager, booking.pk, True, "CASH", str(uuid4()))
        with self.assertRaises(PaymentAmountError):
            PaymentService.record_deposit(self.manager, booking.pk, 0, "CASH", str(uuid4()))
        with self.assertRaises(PaymentError):
            PaymentService.record_deposit(self.manager, booking.pk, booking.deposit_required, "CRYPTO", str(uuid4()))
        with self.assertRaises(PaymentError):
            PaymentService.record_deposit(self.manager, booking.pk, booking.deposit_required, "CASH", "not-a-uuid")
        with self.assertRaises(PaymentError):
            PaymentService.record_deposit(
                self.manager, booking.pk, booking.deposit_required, "CASH", str(uuid4()), reference="x" * 101
            )


class PaymentFlowIntegrationTests(PaymentFixtures, APITestCase):
    """Kiểm thử toàn bộ luồng thu cọc, tất toán, hoàn tiền, phân quyền, summary và revenue."""

    def test_auth_and_role_permissions(self):
        booking = self.create_hold_booking()
        deposit_payload = {
            "amount": booking.deposit_required,
            "method": "CASH",
            "idempotency_key": str(uuid4()),
        }
        settle_payload = {
            "amount": booking.total_amount - booking.deposit_required,
            "method": "BANK_TRANSFER",
            "idempotency_key": str(uuid4()),
        }
        refund_payload = {
            "original_payment_id": 1,
            "amount": 1000,
            "method": "CASH",
            "idempotency_key": str(uuid4()),
        }

        # Thiếu JWT -> 401
        self.client.force_authenticate(None)
        for endpoint, payload in (
            ("deposit/", deposit_payload),
            ("settle/", settle_payload),
            ("refund/", refund_payload),
        ):
            response = self.client.post(f"{MANAGER_BOOKINGS_URL}{booking.pk}/{endpoint}", payload, format="json")
            self.assertEqual(response.status_code, 401)

        # Customer gọi API quản lý thanh toán -> 403
        self.client.force_authenticate(self.customer)
        for endpoint, payload in (
            ("deposit/", deposit_payload),
            ("settle/", settle_payload),
            ("refund/", refund_payload),
        ):
            response = self.client.post(f"{MANAGER_BOOKINGS_URL}{booking.pk}/{endpoint}", payload, format="json")
            self.assertEqual(response.status_code, 403)

        # Booking không tồn tại -> 404
        self.client.force_authenticate(self.manager)
        for endpoint, payload in (
            ("deposit/", deposit_payload),
            ("settle/", settle_payload),
            ("refund/", refund_payload),
        ):
            response = self.client.post(f"{MANAGER_BOOKINGS_URL}999999/{endpoint}", payload, format="json")
            self.assertEqual(response.status_code, 404)

        # Super Admin có toàn bộ quyền Manager
        self.client.force_authenticate(self.super_admin)
        response = self.client.post(f"{MANAGER_BOOKINGS_URL}{booking.pk}/deposit/", deposit_payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["booking_status"], "DEPOSITED")
        self.assertEqual(response.data["recorded_by_id"], self.super_admin.pk)

    def test_full_happy_path_hold_deposit_confirm_settle_and_reports(self):
        # Tổng tiền: 10 * 1.000.000 + 500.000 = 10.500.000; cọc 30% = 3.150.000; còn lại = 7.350.000.
        booking = self.create_hold_booking()
        self.assertEqual(booking.total_amount, 10_500_000)
        self.assertEqual(booking.deposit_required, 3_150_000)

        self.client.force_authenticate(self.manager)
        deposit_key = str(uuid4())
        dep_res = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/deposit/",
            {
                "amount": 3_150_000,
                "method": "BANK_TRANSFER",
                "idempotency_key": deposit_key,
                "reference": "VCB-COC-001",
            },
            format="json",
        )
        self.assertEqual(dep_res.status_code, 201, dep_res.data)
        self.assertEqual(dep_res.data["payment_type"], "DEPOSIT")
        self.assertEqual(dep_res.data["status"], "SUCCESS")
        self.assertEqual(dep_res.data["booking_status"], "DEPOSITED")
        self.assertIsNone(dep_res.data["original_payment_id"])
        self.assertIsNotNone(dep_res.data["paid_at"])

        booking.refresh_from_db()
        self.assertEqual(booking.status, "DEPOSITED")

        # Kiểm tra summary sau khi thu cọc
        summary = self.client.get(f"{BOOKINGS_URL}{booking.pk}/payments/summary/")
        self.assertEqual(summary.status_code, 200)
        self.assertEqual(
            summary.data,
            {"collected": 3_150_000, "refunded": 0, "net": 3_150_000, "remaining": 7_350_000},
        )

        # Chưa confirm thì chưa được settle -> 400
        bad_settle = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/settle/",
            {"amount": 7_350_000, "method": "CASH", "idempotency_key": str(uuid4())},
            format="json",
        )
        self.assertEqual(bad_settle.status_code, 400)

        # Xác nhận đơn (CONFIRMED) qua API của Issue #3
        confirm_res = self.client.post(f"{MANAGER_BOOKINGS_URL}{booking.pk}/confirm/", {}, format="json")
        self.assertEqual(confirm_res.status_code, 200)
        self.assertEqual(confirm_res.data["status"], "CONFIRMED")

        # Sai số tiền tất toán -> 400
        wrong_settle = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/settle/",
            {"amount": 7_000_000, "method": "CASH", "idempotency_key": str(uuid4())},
            format="json",
        )
        self.assertEqual(wrong_settle.status_code, 400)

        # Tất toán đúng số tiền còn lại -> 201 + COMPLETED
        settle_key = str(uuid4())
        settle_res = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/settle/",
            {
                "amount": 7_350_000,
                "method": "CASH",
                "idempotency_key": settle_key,
                "reference": "   ",
            },
            format="json",
        )
        self.assertEqual(settle_res.status_code, 201, settle_res.data)
        self.assertEqual(settle_res.data["payment_type"], "FINAL")
        self.assertEqual(settle_res.data["status"], "SUCCESS")
        self.assertEqual(settle_res.data["booking_status"], "COMPLETED")
        self.assertIsNone(settle_res.data["reference"])

        booking.refresh_from_db()
        self.assertEqual(booking.status, "COMPLETED")

        # Replay settle cùng idempotency_key -> 200, không tạo bản ghi mới
        replay_res = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/settle/",
            {
                "amount": 7_350_000,
                "method": "CASH",
                "idempotency_key": settle_key.upper(),
                "reference": "",
            },
            format="json",
        )
        self.assertEqual(replay_res.status_code, 200)
        self.assertEqual(replay_res.data["id"], settle_res.data["id"])
        self.assertEqual(Payment.objects.filter(booking=booking).count(), 2)

        # Summary & Revenue sau tất toán
        summary = self.client.get(f"{BOOKINGS_URL}{booking.pk}/payments/summary/")
        self.assertEqual(
            summary.data,
            {"collected": 10_500_000, "refunded": 0, "net": 10_500_000, "remaining": 0},
        )
        for period in ("day", "month"):
            rev = self.client.get(REVENUE_URL, {"period": period})
            self.assertEqual(rev.status_code, 200)
            self.assertEqual(len(rev.data), 1)
            self.assertEqual(rev.data[0]["collected"], 10_500_000)
            self.assertEqual(rev.data[0]["refunded"], 0)
            self.assertEqual(rev.data[0]["net"], 10_500_000)

    def test_deposit_validation_expired_hold_and_idempotency_conflicts(self):
        booking_1 = self.create_hold_booking(hall=self.hall)
        booking_2 = self.create_hold_booking(hall=self.hall_2)
        self.client.force_authenticate(self.manager)

        # Sai số tiền cọc -> 400
        wrong_amount = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking_1.pk}/deposit/",
            {"amount": booking_1.deposit_required - 1, "method": "CASH", "idempotency_key": str(uuid4())},
            format="json",
        )
        self.assertEqual(wrong_amount.status_code, 400)
        booking_1.refresh_from_db()
        self.assertEqual(booking_1.status, "HOLD")

        # HOLD hết hạn -> hủy đơn và trả 400
        Booking.objects.filter(pk=booking_1.pk).update(hold_expires_at=timezone.now() - timedelta(minutes=1))
        expired_res = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking_1.pk}/deposit/",
            {"amount": booking_1.deposit_required, "method": "CASH", "idempotency_key": str(uuid4())},
            format="json",
        )
        self.assertEqual(expired_res.status_code, 400)
        booking_1.refresh_from_db()
        self.assertEqual(booking_1.status, "CANCELLED")
        self.assertEqual(booking_1.cancellation_reason, "Hết hạn giữ chỗ")
        self.assertIsNotNone(booking_1.cancelled_at)
        self.assertFalse(Payment.objects.filter(booking=booking_1).exists())

        # Thu cọc thành công cho booking_2
        key = str(uuid4())
        payload = {
            "amount": booking_2.deposit_required,
            "method": "CASH",
            "idempotency_key": key,
            "reference": "REF-DUP-01",
        }
        first = self.client.post(f"{MANAGER_BOOKINGS_URL}{booking_2.pk}/deposit/", payload, format="json")
        self.assertEqual(first.status_code, 201)

        # Gửi lại đúng payload + cùng key -> 200
        replay = self.client.post(f"{MANAGER_BOOKINGS_URL}{booking_2.pk}/deposit/", payload, format="json")
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.data["id"], first.data["id"])

        # Đổi amount -> 409 kèm mã idempotency_conflict
        conflict_amount = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking_2.pk}/deposit/",
            {**payload, "amount": booking_2.deposit_required + 1000},
            format="json",
        )
        self.assertEqual(conflict_amount.status_code, 409)
        self.assertEqual(conflict_amount.data["code"], "idempotency_conflict")
        self.assertIn("detail", conflict_amount.data)

        # Đổi method -> 409 kèm mã idempotency_conflict
        conflict_method = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking_2.pk}/deposit/",
            {**payload, "method": "BANK_TRANSFER"},
            format="json",
        )
        self.assertEqual(conflict_method.status_code, 409)
        self.assertEqual(conflict_method.data["code"], "idempotency_conflict")

        # Đổi booking -> 409 kèm mã idempotency_conflict
        conflict_booking = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking_1.pk}/deposit/",
            payload,
            format="json",
        )
        self.assertEqual(conflict_booking.status_code, 409)
        self.assertEqual(conflict_booking.data["code"], "idempotency_conflict")

        # Dùng key của DEPOSIT sang endpoint settle -> 409 kèm mã idempotency_conflict
        conflict_type = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking_2.pk}/settle/",
            payload,
            format="json",
        )
        self.assertEqual(conflict_type.status_code, 409)
        self.assertEqual(conflict_type.data["code"], "idempotency_conflict")

        # Trùng reference trên đơn mới với idempotency_key khác -> 400
        booking_3 = self.create_hold_booking(hall=self.hall, shift="DINNER")
        dup_ref = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking_3.pk}/deposit/",
            {
                "amount": booking_3.deposit_required,
                "method": "CASH",
                "idempotency_key": str(uuid4()),
                "reference": "REF-DUP-01",
            },
            format="json",
        )
        self.assertEqual(dup_ref.status_code, 400)
        booking_3.refresh_from_db()
        self.assertEqual(booking_3.status, "HOLD")

    def test_settle_after_reschedule_uses_updated_remaining_amount(self):
        booking = self.create_hold_booking(shift="LUNCH")
        self.client.force_authenticate(self.manager)
        dep = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/deposit/",
            {"amount": booking.deposit_required, "method": "CASH", "idempotency_key": str(uuid4())},
            format="json",
        )
        self.assertEqual(dep.status_code, 201)

        # Đổi sang ca DINNER (phụ thu +10% trên 10.000.000 = +1.000.000 -> tổng mới 11.500.000, cọc giữ 3.150.000)
        resched = self.client.post(
            f"{BOOKINGS_URL}{booking.pk}/reschedule/",
            {"event_date": self.day.isoformat(), "shift": "DINNER"},
            format="json",
        )
        self.assertEqual(resched.status_code, 200)
        self.assertEqual(resched.data["total_amount"], 11_500_000)

        self.assertEqual(
            self.client.post(f"{MANAGER_BOOKINGS_URL}{booking.pk}/confirm/", {}, format="json").status_code,
            200,
        )
        # Số còn lại phải là 11.500.000 - 3.150.000 = 8.350.000
        settle = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/settle/",
            {"amount": 8_350_000, "method": "BANK_TRANSFER", "idempotency_key": str(uuid4())},
            format="json",
        )
        self.assertEqual(settle.status_code, 201)
        self.assertEqual(settle.data["booking_status"], "COMPLETED")

    def test_refund_partial_multiple_times_snapshot_rules_and_reports(self):
        # event_date cách 30 ngày (>= 14 ngày) -> tỷ lệ hoàn 80% trên số tiền đã thu 3.150.000 = 2.520.000
        booking = self.create_hold_booking()
        self.client.force_authenticate(self.manager)

        dep_res = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/deposit/",
            {"amount": 3_150_000, "method": "BANK_TRANSFER", "idempotency_key": str(uuid4())},
            format="json",
        )
        self.assertEqual(dep_res.status_code, 201)
        deposit_id = dep_res.data["id"]

        # Chưa hủy đơn -> hoàn tiền trả 400
        self.assertEqual(
            self.client.post(
                f"{MANAGER_BOOKINGS_URL}{booking.pk}/refund/",
                {
                    "original_payment_id": deposit_id,
                    "amount": 1_000_000,
                    "method": "BANK_TRANSFER",
                    "idempotency_key": str(uuid4()),
                },
                format="json",
            ).status_code,
            400,
        )

        # Đổi chính sách giá hiện hành sang hoàn 0% để chứng minh refund đọc từ pricing_snapshot cũ
        self.policy.is_active = False
        self.policy.save(update_fields=["is_active"])
        PricingPolicy.objects.create(
            code="P-G02",
            name="Chính sách mới không hoàn",
            is_active=True,
            config={**self.policy.config, "refund_rules": [{"min_days_before": 0, "refund_rate": "0"}]},
        )

        # Hủy đơn -> refundable_amount phải bằng 2.520.000 theo snapshot lúc đặt
        cancel_res = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/cancel/",
            {"reason": "Khách đổi kế hoạch"},
            format="json",
        )
        self.assertEqual(cancel_res.status_code, 200)
        self.assertEqual(cancel_res.data, {"status": "CANCELLED", "refundable_amount": 2_520_000})

        # Hoàn lần 1: 1.000.000 -> 201
        refund_key_1 = str(uuid4())
        ref1 = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/refund/",
            {
                "original_payment_id": deposit_id,
                "amount": 1_000_000,
                "method": "BANK_TRANSFER",
                "idempotency_key": refund_key_1,
            },
            format="json",
        )
        self.assertEqual(ref1.status_code, 201, ref1.data)
        self.assertEqual(ref1.data["payment_type"], "REFUND")
        self.assertEqual(ref1.data["status"], "SUCCESS")
        self.assertEqual(ref1.data["original_payment_id"], deposit_id)
        self.assertEqual(ref1.data["booking_status"], "CANCELLED")

        # Replay hoàn lần 1 cùng key -> 200
        ref1_replay = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/refund/",
            {
                "original_payment_id": deposit_id,
                "amount": 1_000_000,
                "method": "BANK_TRANSFER",
                "idempotency_key": refund_key_1,
            },
            format="json",
        )
        self.assertEqual(ref1_replay.status_code, 200)
        self.assertEqual(ref1_replay.data["id"], ref1.data["id"])

        # Không được hoàn từ một giao dịch REFUND -> 400
        ref_from_refund = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/refund/",
            {
                "original_payment_id": ref1.data["id"],
                "amount": 100_000,
                "method": "BANK_TRANSFER",
                "idempotency_key": str(uuid4()),
            },
            format="json",
        )
        self.assertEqual(ref_from_refund.status_code, 400)

        # Hoàn lần 2: đúng phần còn lại trong hạn mức (1.520.000) -> 201
        ref2 = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/refund/",
            {
                "original_payment_id": deposit_id,
                "amount": 1_520_000,
                "method": "CASH",
                "idempotency_key": str(uuid4()),
            },
            format="json",
        )
        self.assertEqual(ref2.status_code, 201, ref2.data)

        # Hoàn lần 3: thêm 1 VNĐ -> vượt hạn mức 2.520.000 -> 400
        ref3 = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/refund/",
            {
                "original_payment_id": deposit_id,
                "amount": 1,
                "method": "CASH",
                "idempotency_key": str(uuid4()),
            },
            format="json",
        )
        self.assertEqual(ref3.status_code, 400)

        # Kiểm tra summary & revenue phản ánh chính xác sau thu cọc + hoàn tiền
        summary = self.client.get(f"{BOOKINGS_URL}{booking.pk}/payments/summary/")
        self.assertEqual(
            summary.data,
            {"collected": 3_150_000, "refunded": 2_520_000, "net": 630_000, "remaining": 0},
        )
        rev = self.client.get(REVENUE_URL, {"period": "day"})
        self.assertEqual(rev.status_code, 200)
        self.assertEqual(rev.data[0]["collected"], 3_150_000)
        self.assertEqual(rev.data[0]["refunded"], 2_520_000)
        self.assertEqual(rev.data[0]["net"], 630_000)

    def test_refund_rejects_invalid_original_payment_and_respects_vietnam_timezone(self):
        booking_a = self.create_hold_booking(hall=self.hall)
        booking_b = self.create_hold_booking(hall=self.hall_2)
        self.client.force_authenticate(self.manager)

        dep_a = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking_a.pk}/deposit/",
            {"amount": booking_a.deposit_required, "method": "CASH", "idempotency_key": str(uuid4())},
            format="json",
        ).data["id"]
        dep_b = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking_b.pk}/deposit/",
            {"amount": booking_b.deposit_required, "method": "CASH", "idempotency_key": str(uuid4())},
            format="json",
        ).data["id"]

        # Tạo thêm giao dịch FAILED trên booking_a để kiểm tra từ chối hoàn từ giao dịch FAILED
        failed_payment = Payment.objects.create(
            booking=booking_a,
            recorded_by=self.manager,
            payment_type="FINAL",
            method="BANK_TRANSFER",
            status="FAILED",
            amount=1_000_000,
            idempotency_key=str(uuid4()),
            paid_at=None,
        )

        # Hủy booking_a ở thời điểm 01:00 sáng giờ Việt Nam, đúng 7 ngày trước event_date (ăn mốc 50%)
        vn_tz = ZoneInfo("Asia/Ho_Chi_Minh")
        cancel_day = booking_a.event_date - timedelta(days=7)
        cancel_at_vn = datetime(cancel_day.year, cancel_day.month, cancel_day.day, 1, 0, tzinfo=vn_tz)
        Booking.objects.filter(pk=booking_a.pk).update(
            status="CANCELLED",
            cancelled_at=cancel_at_vn,
            cancellation_reason="Hủy đúng mốc 7 ngày giờ VN",
        )

        # original_payment thuộc booking khác -> 400
        self.assertEqual(
            self.client.post(
                f"{MANAGER_BOOKINGS_URL}{booking_a.pk}/refund/",
                {
                    "original_payment_id": dep_b,
                    "amount": 500_000,
                    "method": "CASH",
                    "idempotency_key": str(uuid4()),
                },
                format="json",
            ).status_code,
            400,
        )

        # original_payment status FAILED -> 400
        self.assertEqual(
            self.client.post(
                f"{MANAGER_BOOKINGS_URL}{booking_a.pk}/refund/",
                {
                    "original_payment_id": failed_payment.pk,
                    "amount": 500_000,
                    "method": "CASH",
                    "idempotency_key": str(uuid4()),
                },
                format="json",
            ).status_code,
            400,
        )

        # 50% của 3.150.000 = 1.575.000; hoàn 1.575.001 -> 400, hoàn đúng 1.575.000 -> 201
        self.assertEqual(
            self.client.post(
                f"{MANAGER_BOOKINGS_URL}{booking_a.pk}/refund/",
                {
                    "original_payment_id": dep_a,
                    "amount": 1_575_001,
                    "method": "CASH",
                    "idempotency_key": str(uuid4()),
                },
                format="json",
            ).status_code,
            400,
        )
        ok_refund = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking_a.pk}/refund/",
            {
                "original_payment_id": dep_a,
                "amount": 1_575_000,
                "method": "CASH",
                "idempotency_key": str(uuid4()),
            },
            format="json",
        )
        self.assertEqual(ok_refund.status_code, 201, ok_refund.data)

        # Cùng key nhưng đổi original_payment_id -> 409 kèm mã idempotency_conflict
        conflict_refund = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking_a.pk}/refund/",
            {
                "original_payment_id": dep_b,
                "amount": 1_575_000,
                "method": "CASH",
                "idempotency_key": ok_refund.data["idempotency_key"],
            },
            format="json",
        )
        self.assertEqual(conflict_refund.status_code, 409)
        self.assertEqual(conflict_refund.data["code"], "idempotency_conflict")

    def test_refund_cannot_exceed_single_original_payment_amount(self):
        # Chính sách hoàn 100%, đơn có cả DEPOSIT (3.150.000) và FINAL (7.350.000), tổng hạn mức 10.500.000
        self.policy.config = {**self.policy.config, "refund_rules": [{"min_days_before": 0, "refund_rate": "1.0"}]}
        self.policy.save(update_fields=["config"])

        booking = self.create_hold_booking()
        self.client.force_authenticate(self.manager)
        dep = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/deposit/",
            {"amount": 3_150_000, "method": "CASH", "idempotency_key": str(uuid4())},
            format="json",
        ).data["id"]
        self.client.post(f"{MANAGER_BOOKINGS_URL}{booking.pk}/confirm/", {}, format="json")
        self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/settle/",
            {"amount": 7_350_000, "method": "CASH", "idempotency_key": str(uuid4())},
            format="json",
        )
        # Giả lập trạng thái CANCELLED để kiểm tra ràng buộc tổng hoàn trên 1 original_payment
        Booking.objects.filter(pk=booking.pk).update(status="CANCELLED", cancelled_at=timezone.now())

        # Cố hoàn 3.150.001 trên giao dịch DEPOSIT (chỉ có 3.150.000) -> 400 dù hạn mức cả đơn là 10.500.000
        res = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/refund/",
            {
                "original_payment_id": dep,
                "amount": 3_150_001,
                "method": "CASH",
                "idempotency_key": str(uuid4()),
            },
            format="json",
        )
        self.assertEqual(res.status_code, 400)

    def test_deposit_past_event_date_hold_auto_cancels_and_commits(self):
        booking = self.create_hold_booking()
        past_date = timezone.localdate() - timedelta(days=1)
        Booking.objects.filter(pk=booking.pk).update(
            event_date=past_date,
            hold_expires_at=timezone.now() + timedelta(hours=12),
        )
        self.client.force_authenticate(self.manager)
        response = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/deposit/",
            {"amount": booking.deposit_required, "method": "CASH", "idempotency_key": str(uuid4())},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        booking.refresh_from_db()
        self.assertEqual(booking.status, "CANCELLED")
        self.assertEqual(booking.cancellation_reason, "Hết hạn giữ chỗ")
        self.assertIsNotNone(booking.cancelled_at)
        self.assertFalse(Payment.objects.filter(booking=booking).exists())

    def test_refundable_balance_with_prior_refund_before_cancelled_at(self):
        # Đã thu 3.150.000 và có 1 khoản hoàn 150.000 trước khi hủy -> thực thu tại lúc hủy là 3.000.000.
        # Hủy trước 30 ngày (tỷ lệ hoàn 80%) -> hạn mức hoàn tối đa = 2.400.000.
        booking = self.create_hold_booking()
        deposit, _ = PaymentService.record_deposit(
            self.manager, booking.pk, booking.deposit_required, "BANK_TRANSFER", str(uuid4())
        )
        now = timezone.now()
        Payment.objects.create(
            booking=booking,
            recorded_by=self.manager,
            original_payment=deposit,
            payment_type="REFUND",
            method="BANK_TRANSFER",
            status="SUCCESS",
            amount=150_000,
            idempotency_key=str(uuid4()),
            paid_at=now - timedelta(hours=2),
        )
        Booking.objects.filter(pk=booking.pk).update(
            status="CANCELLED",
            cancelled_at=now - timedelta(hours=1),
            cancellation_reason="Khách hủy sau hoàn điều chỉnh",
        )
        booking.refresh_from_db()

        self.assertEqual(PaymentService.refundable_balance(booking, booking.cancelled_at), 2_400_000)

        self.client.force_authenticate(self.manager)
        # Hoàn 1.000.000 sau khi hủy -> còn lại 1.400.000
        res1 = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/refund/",
            {
                "original_payment_id": deposit.pk,
                "amount": 1_000_000,
                "method": "BANK_TRANSFER",
                "idempotency_key": str(uuid4()),
            },
            format="json",
        )
        self.assertEqual(res1.status_code, 201, res1.data)
        self.assertEqual(PaymentService.refundable_balance(booking, booking.cancelled_at), 1_400_000)

        # Cố hoàn 1.400.001 vượt hạn mức còn lại -> 400
        res2 = self.client.post(
            f"{MANAGER_BOOKINGS_URL}{booking.pk}/refund/",
            {
                "original_payment_id": deposit.pk,
                "amount": 1_400_001,
                "method": "BANK_TRANSFER",
                "idempotency_key": str(uuid4()),
            },
            format="json",
        )
        self.assertEqual(res2.status_code, 400)


class PaymentAdminTests(PaymentFixtures, APITestCase):
    """Kiểm thử phân quyền chỉ đọc hoàn toàn của PaymentAdmin trên Django Admin."""

    def test_admin_is_fully_read_only_for_manager_and_super_admin(self):
        booking = self.create_hold_booking()
        success_payment, _ = PaymentService.record_deposit(
            self.manager, booking.pk, booking.deposit_required, "CASH", str(uuid4())
        )
        failed_payment = Payment.objects.create(
            booking=booking,
            recorded_by=self.manager,
            payment_type="FINAL",
            method="CASH",
            status="FAILED",
            amount=1_000_000,
            idempotency_key=str(uuid4()),
            paid_at=None,
        )

        for staff_user in (self.manager, self.super_admin):
            self.client.force_login(staff_user)
            # Xem được changelist và trang chi tiết của cả giao dịch SUCCESS và FAILED
            self.assertEqual(self.client.get("/admin/payments/payment/").status_code, 200)
            self.assertEqual(self.client.get(f"/admin/payments/payment/{success_payment.pk}/change/").status_code, 200)
            self.assertEqual(self.client.get(f"/admin/payments/payment/{failed_payment.pk}/change/").status_code, 200)
            # Tắt thêm mới, tắt sửa và tắt xóa trên toàn bộ bản ghi thanh toán
            self.assertEqual(self.client.get("/admin/payments/payment/add/").status_code, 403)
            for payment in (success_payment, failed_payment):
                self.assertEqual(self.client.post(f"/admin/payments/payment/{payment.pk}/delete/").status_code, 403)
                post_res = self.client.post(
                    f"/admin/payments/payment/{payment.pk}/change/",
                    {"method": "BANK_TRANSFER", "reference": "", "amount": 1, "_save": "Save"},
                )
                self.assertEqual(post_res.status_code, 403)

        success_payment.refresh_from_db()
        failed_payment.refresh_from_db()
        self.assertEqual(success_payment.amount, booking.deposit_required)
        self.assertEqual(failed_payment.amount, 1_000_000)
        self.assertEqual(failed_payment.status, "FAILED")


class PaymentConcurrencyTests(PaymentFixtures, APITransactionTestCase):
    """Kiểm thử đồng thời trên PostgreSQL với select_for_update() và unique constraint idempotency_key."""

    def setUp(self):
        # TransactionTestCase flush toàn bộ bảng giữa các test nên cần bảo đảm nhóm Manager tồn tại.
        Group.objects.get_or_create(name="Manager")
        super().setUp()

    def _run_concurrent_posts(self, requests_spec):
        self.assertEqual(connection.vendor, "postgresql")
        barrier = Barrier(len(requests_spec))

        def worker(url, payload):
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(self.manager)
                barrier.wait(timeout=10)
                return client.post(url, payload, format="json").status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=len(requests_spec)) as pool:
            futures = [pool.submit(worker, url, payload) for url, payload in requests_spec]
            return sorted(future.result(timeout=30) for future in futures)

    def test_concurrent_same_key_same_booking_is_idempotent(self):
        booking = self.create_hold_booking()
        key = str(uuid4())
        payload = {"amount": booking.deposit_required, "method": "CASH", "idempotency_key": key}
        url = f"{MANAGER_BOOKINGS_URL}{booking.pk}/deposit/"

        statuses = self._run_concurrent_posts([(url, payload), (url, payload)])
        self.assertEqual(statuses, [200, 201])
        self.assertEqual(Payment.objects.filter(booking=booking, payment_type="DEPOSIT").count(), 1)

    def test_concurrent_different_keys_same_booking_allows_only_one_deposit(self):
        booking = self.create_hold_booking()
        url = f"{MANAGER_BOOKINGS_URL}{booking.pk}/deposit/"
        specs = [
            (url, {"amount": booking.deposit_required, "method": "CASH", "idempotency_key": str(uuid4())}),
            (url, {"amount": booking.deposit_required, "method": "CASH", "idempotency_key": str(uuid4())}),
        ]

        statuses = self._run_concurrent_posts(specs)
        self.assertEqual(statuses, [201, 400])
        self.assertEqual(Payment.objects.filter(booking=booking, payment_type="DEPOSIT").count(), 1)

    def test_concurrent_same_key_different_bookings_returns_conflict(self):
        booking_1 = self.create_hold_booking(hall=self.hall)
        booking_2 = self.create_hold_booking(hall=self.hall_2)
        shared_key = str(uuid4())
        specs = [
            (
                f"{MANAGER_BOOKINGS_URL}{booking_1.pk}/deposit/",
                {"amount": booking_1.deposit_required, "method": "CASH", "idempotency_key": shared_key},
            ),
            (
                f"{MANAGER_BOOKINGS_URL}{booking_2.pk}/deposit/",
                {"amount": booking_2.deposit_required, "method": "CASH", "idempotency_key": shared_key},
            ),
        ]

        statuses = self._run_concurrent_posts(specs)
        self.assertEqual(statuses, [201, 409])
        self.assertEqual(Payment.objects.filter(idempotency_key=shared_key).count(), 1)
