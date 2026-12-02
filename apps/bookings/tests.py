from datetime import timedelta
from django.utils import timezone
from rest_framework.test import APITestCase
from apps.bookings.models import Booking
from apps.catalog.models import Hall, MenuPackage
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
