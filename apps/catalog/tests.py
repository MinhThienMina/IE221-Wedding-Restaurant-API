from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from rest_framework.test import APITestCase
from .models import Hall, MenuPackage, ExtraService


class CatalogTests(APITestCase):
    def test_public_lists(self):
        cases = [
            ("halls", Hall, dict(min_tables=1,max_tables=9)),
            ("menu-packages", MenuPackage, dict(price_config={"base_price_per_table":0,"tiers":[]})),
            ("extra-services", ExtraService, dict(unit="UNIT",price_config={"unit_price":0})),
        ]
        for route, model, fields in cases:
            url = f"/api/v1/{route}/"
            for active in (True, False):
                model.objects.create(code=str(active),name="Demo",is_active=active,**fields)
            res = self.client.get(url)
            self.assertEqual(res.status_code, 200)
            self.assertEqual([item["code"] for item in res.data], ["True"])
            for method in ("post","put","patch","delete"):
                self.assertEqual(getattr(self.client,method)(url).status_code,405)
            pk = model.objects.get(is_active=True).pk
            self.assertEqual(self.client.get(f"{url}{pk}/").status_code,200)
            pk = model.objects.get(is_active=False).pk
            self.assertEqual(self.client.get(f"{url}{pk}/").status_code,404)

    def test_hall_constraint(self):
        for minimum, maximum in ((0,2),(3,2)):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Hall.objects.create(code="A",name="A",min_tables=minimum,max_tables=maximum)

    def test_invalid_json(self):
        for model, config in ((ExtraService,{"unit_price":True}), (MenuPackage,{"tiers":[]}),
                              (MenuPackage,{"base_price_per_table":0,"tiers":{}})):
            with self.assertRaises(ValidationError):
                model(price_config=config).clean()

    def test_menu_tier_thresholds(self):
        for thresholds in ([0], [5, 5]):
            with self.subTest(thresholds=thresholds), self.assertRaises(ValidationError):
                tiers = [{"min_tables": n, "price_per_table": 100} for n in thresholds]
                MenuPackage(price_config={"base_price_per_table": 120, "tiers": tiers}).clean()

    def test_valid_tier_thresholds(self):
        tiers = [{"min_tables": n, "price_per_table": 100} for n in (10, 20)]
        MenuPackage(price_config={"base_price_per_table": 120, "tiers": tiers}).clean()
