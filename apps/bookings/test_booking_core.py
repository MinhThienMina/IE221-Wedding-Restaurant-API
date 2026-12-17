from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from django.db import close_old_connections, connection
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase

from apps.bookings.models import Booking, BookingServiceLine
from apps.catalog.models import ExtraService, Hall, MenuPackage
from apps.payments.models import Payment
from apps.pricing.models import PricingPolicy, Promotion
from apps.users.models import User

BOOKINGS = "/api/v1/bookings/"
AVAILABILITY = "/api/v1/availability/"
MANAGER_BOOKINGS = "/api/v1/manager/bookings/"
SLOT_CONFLICT = {"code": "slot_conflict", "detail": "Sảnh đã có tiệc trong ca này."}


class BookingFixtures:
    def setUp(self):
        super().setUp()
        self.customer = User.objects.create_user("khach", "khach@example.org", phone="0901000001")
        self.other = User.objects.create_user("khach-khac", "khac@example.org", phone="0901000002")
        self.manager = User.objects.create_user(
            "quanly", "quanly@example.org", phone="0901000003", role=User.Role.MANAGER
        )
        self.day = timezone.localdate() + timedelta(days=60)
        self.hall = Hall.objects.create(code="S01", name="Sảnh Sen", min_tables=1, max_tables=20)
        self.menu = MenuPackage.objects.create(
            code="M01", name="Thực đơn Sen", price_config={"base_price_per_table": 100000, "tiers": []}
        )
        self.extra = ExtraService.objects.create(
            code="D01", name="Trang trí", unit=ExtraService.Unit.PACKAGE, price_config={"unit_price": 20000}
        )
        self.policy = PricingPolicy.objects.create(
            code="G01", name="Chính sách thường", is_active=True,
            config={
                "weekend_rate": "0",
                "weekend_weekdays": [5, 6],
                "shift_rates": {"LUNCH": "0", "DINNER": "0.10"},
                "holiday_dates": [],
                "holiday_rate": "0",
                "deposit_rate": "0.30",
                "hold_hours": 24,
                "refund_rules": [{"min_days_before": 7, "refund_rate": "0.50"}],
            },
        )
        self.payload = {
            "hall_id": self.hall.pk, "menu_package_id": self.menu.pk,
            "event_date": self.day.isoformat(), "shift": "LUNCH", "table_count": 2,
            "services": [{"service_id": self.extra.pk, "quantity": 2}],
            "contact_name": "Lan", "contact_phone": "0901000001",
        }
        self.client.force_authenticate(self.customer)

    def create_booking(self):
        response = self.client.post(BOOKINGS, self.payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return Booking.objects.get(pk=response.data["id"])


class BookingCoreTests(BookingFixtures, APITestCase):
    def test_quote_saves_the_same_price_and_reschedule_uses_snapshot(self):
        promotion = Promotion.objects.create(
            code="GIAM", name="Giảm cố định", start_date=self.day, end_date=self.day + timedelta(days=1),
            rules={"discount_type": "FIXED", "value": 10000},
        )
        self.payload["promotion_code"] = promotion.code
        response = self.client.post(BOOKINGS + "quote/", self.payload, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["total_amount"], 230000)
        self.assertEqual(response.data["deposit_required"], 69000)
        self.assertFalse(Booking.objects.exists())

        booking = self.create_booking()
        self.assertEqual(booking.pricing_snapshot["policy"], self.policy.config)
        self.assertEqual(booking.pricing_snapshot["promotion"]["code"], promotion.code)
        self.assertEqual(booking.bookingserviceline_set.get().service_name_snapshot, self.extra.name)

        response = self.client.post(
            f"{BOOKINGS}{booking.pk}/reschedule/",
            {"event_date": (self.day + timedelta(days=1)).isoformat(), "shift": "DINNER"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["total_amount"], 250000)
        booking.refresh_from_db()
        self.assertEqual(booking.pricing_snapshot["total_amount"], 250000)

    def test_public_availability_lists_active_halls_and_expires_hold(self):
        booking = self.create_booking()
        inactive = Hall.objects.create(code="S02", name="Sảnh cũ", min_tables=1, max_tables=10, is_active=False)
        self.assertNotEqual(inactive.pk, self.hall.pk)
        self.client.force_authenticate(None)
        query = {"event_date": self.day.isoformat(), "shift": "LUNCH"}
        self.assertEqual(self.client.get(AVAILABILITY, query).json(), [{"hall_id": self.hall.pk, "available": False}])
        Booking.objects.filter(pk=booking.pk).update(hold_expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.get(AVAILABILITY, query).json(), [{"hall_id": self.hall.pk, "available": True}])
        booking.refresh_from_db()
        self.assertEqual(booking.status, "CANCELLED")
        self.assertEqual(booking.cancellation_reason, "Hết hạn giữ chỗ")
        self.assertIsNotNone(booking.cancelled_at)

    def test_create_reclaims_expired_hold_without_availability_request(self):
        old = self.create_booking()
        self.assertEqual(self.client.post(BOOKINGS, self.payload, format="json").json(), SLOT_CONFLICT)
        Booking.objects.filter(pk=old.pk).update(hold_expires_at=timezone.now() - timedelta(seconds=1))
        new = self.create_booking()
        old.refresh_from_db()
        self.assertEqual((old.status, new.status), ("CANCELLED", "HOLD"))

    def test_only_owner_can_manage_booking_and_customer_cannot_call_manager(self):
        booking = self.create_booking()
        url = f"{BOOKINGS}{booking.pk}/"
        self.assertEqual(self.client.get(url).data["id"], booking.pk)
        self.assertEqual(self.client.post(f"{MANAGER_BOOKINGS}{booking.pk}/confirm/").status_code, 403)
        self.client.force_authenticate(self.other)
        for method, endpoint in (("get", url), ("put", url), ("delete", url), ("post", url + "cancel/")):
            with self.subTest(method=method):
                self.assertEqual(getattr(self.client, method)(endpoint).status_code, 404)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(url).status_code, 401)

    def test_update_reprices_services_and_delete_preserves_order(self):
        booking = self.create_booking()
        url = f"{BOOKINGS}{booking.pk}/"
        response = self.client.put(
            url, {"table_count": 3, "services": [{"service_id": self.extra.pk, "quantity": 1}]}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["total_amount"], 320000)
        self.assertEqual(response.data["contact_name"], self.payload["contact_name"])
        booking.refresh_from_db()
        self.assertEqual(booking.pricing_snapshot["total_amount"], 320000)
        self.assertEqual(BookingServiceLine.objects.get(booking=booking).quantity, 1)

        self.assertEqual(self.client.delete(url).status_code, 204)
        booking.refresh_from_db()
        self.assertEqual(booking.status, "CANCELLED")
        self.assertTrue(BookingServiceLine.objects.filter(booking=booking).exists())
        self.create_booking()

    def test_update_and_delete_reject_expired_and_non_hold_bookings(self):
        booking = self.create_booking()
        url = f"{BOOKINGS}{booking.pk}/"
        for state, expiry in (
            ("HOLD", timezone.now() - timedelta(seconds=1)),
            ("DEPOSITED", timezone.now() + timedelta(hours=1)),
            ("CONFIRMED", timezone.now() + timedelta(hours=1)),
        ):
            with self.subTest(state=state):
                Booking.objects.filter(pk=booking.pk).update(status=state, hold_expires_at=expiry)
                self.assertEqual(self.client.put(url, {"table_count": 3}, format="json").status_code, 400)
                self.assertEqual(self.client.delete(url).status_code, 400)

    def test_cancel_and_confirm_apply_roles_states_and_net_payment(self):
        booking = self.create_booking()
        url = f"{BOOKINGS}{booking.pk}/"
        manager_url = f"{MANAGER_BOOKINGS}{booking.pk}/"
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.post(MANAGER_BOOKINGS, self.payload, format="json").status_code, 405)
        self.assertEqual(self.client.post(manager_url + "confirm/").status_code, 400)
        Booking.objects.filter(pk=booking.pk).update(status="DEPOSITED")
        deposit = Payment.objects.create(
            booking=booking, payment_type="DEPOSIT", status="SUCCESS", amount=72000, method="CASH",
            recorded_by=self.manager, idempotency_key="deposit-test", paid_at=timezone.now(),
        )
        Payment.objects.create(
            booking=booking, payment_type="REFUND", status="SUCCESS", amount=12000, method="CASH",
            recorded_by=self.manager, idempotency_key="refund-test", paid_at=timezone.now(),
            original_payment=deposit,
        )
        Payment.objects.create(
            booking=booking, payment_type="FINAL", status="FAILED", amount=10000, method="CASH",
            recorded_by=self.manager, idempotency_key="failed-test",
        )
        self.assertEqual(self.client.post(manager_url + "confirm/").data["status"], "CONFIRMED")
        self.assertEqual(self.client.post(manager_url + "confirm/").status_code, 400)
        self.client.force_authenticate(self.customer)
        self.assertEqual(self.client.post(url + "cancel/").status_code, 400)
        self.client.force_authenticate(self.manager)
        response = self.client.post(manager_url + "cancel/", {"reason": "Khách yêu cầu"}, format="json")
        self.assertEqual(response.json(), {"status": "CANCELLED", "refundable_amount": 30000})
        booking.refresh_from_db()
        self.assertEqual(booking.cancellation_reason, "Khách yêu cầu")
        self.assertEqual(booking.payment_set.count(), 3)
        self.assertEqual(self.client.post(manager_url + "cancel/").status_code, 400)
        self.client.force_authenticate(self.customer)
        replacement = self.create_booking()
        self.assertEqual(
            self.client.post(f"{BOOKINGS}{replacement.pk}/cancel/").json(),
            {"status": "CANCELLED", "refundable_amount": 0},
        )

    def test_quote_rejects_invalid_selection_and_missing_policy(self):
        invalid = (
            {"table_count": 21},
            {"event_date": (timezone.localdate() - timedelta(days=1)).isoformat()},
            {"menu_package_id": self.menu.pk + 100},
            {"services": self.payload["services"] * 2},
            {"services": [{"service_id": self.extra.pk, "quantity": 0}]},
            {"promotion_code": "KHONG_CO"},
        )
        for patch in invalid:
            with self.subTest(patch=patch):
                response = self.client.post(BOOKINGS + "quote/", {**self.payload, **patch}, format="json")
                self.assertEqual(response.status_code, 400, response.data)
        PricingPolicy.objects.filter(pk=self.policy.pk).update(is_active=False)
        response = self.client.post(BOOKINGS + "quote/", self.payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("chính sách giá", response.data["detail"])


class BookingConcurrencyTests(BookingFixtures, APITransactionTestCase):
    def test_two_customers_cannot_hold_same_slot(self):
        self.assertEqual(connection.vendor, "postgresql")
        ready = Barrier(2)

        def request_hold(customer):
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(customer)
                ready.wait(timeout=10)
                response = client.post(BOOKINGS, self.payload, format="json")
                return response.status_code, response.json()
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(request_hold, customer) for customer in (self.customer, self.other)]
            results = dict(future.result(timeout=30) for future in futures)

        self.assertEqual(set(results), {201, 400})
        self.assertEqual(results[400], SLOT_CONFLICT)
        self.assertEqual(Booking.objects.filter(hall=self.hall, event_date=self.day, shift="LUNCH").count(), 1)
