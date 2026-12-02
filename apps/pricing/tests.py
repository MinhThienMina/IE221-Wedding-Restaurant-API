from datetime import date, timedelta
from django.test import SimpleTestCase
from .engine.pricing import menu_price, promotion_discount


class PriceBoundaries(SimpleTestCase):
    def test_table_threshold(self):
        config = {"base_price_per_table":100,"tiers":[{"min_tables":30,"price_per_table":80}]}
        self.assertEqual([menu_price(config,n) for n in (29,30,31)], [100,80,80])

    def test_cap_and_dates(self):
        start, end = date(2027,1,1), date(2027,1,31)
        rules = {"discount_type":"PERCENT","value":"0.10","max_discount":100}
        for day in (start,end):
            for subtotal, expected in ((990,99),(1000,100),(1100,100)):
                self.assertEqual(promotion_discount(rules,start,end,day,subtotal,20),expected)
        for day in (start-timedelta(days=1),end+timedelta(days=1)):
            self.assertIsNone(promotion_discount(rules,start,end,day,1000,20))

    def test_nullable_limits_and_zero_cap(self):
        day = date(2027, 5, 1)
        rules = {"discount_type": "FIXED", "value": 150, "max_discount": None,
                 "min_tables": None, "min_subtotal": None}
        self.assertEqual(promotion_discount(rules, day, day, day, 100, 2), 100)
        rules["max_discount"] = 0
        self.assertEqual(promotion_discount(rules, day, day, day, 100, 2), 0)
