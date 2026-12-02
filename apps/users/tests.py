from rest_framework.test import APITestCase
from .models import User


class AccountTests(APITestCase):
    base = "/api/v1/"
    password = "Demo-Catalogue!9371"

    def register(self, **overrides):
        data = dict(username="guest", password=self.password, email="g@example.org", phone="09123")
        return self.client.post(self.base + "auth/register/", data | overrides, format="json")

    def make(self, role):
        return User.objects.create_user(role, role+"@example.org", self.password, phone="090", role=role)

    def token(self, name, password):
        return self.client.post(self.base+"auth/token/", {"username": name, "password": password})

    def test_registration(self):
        res = self.register(role="SUPER_ADMIN", is_active=False, is_staff=True, is_superuser=True)
        user = User.objects.get()
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data, {"id": user.pk, "role": "CUSTOMER"})
        self.assertTrue(user.is_active and user.check_password(self.password))
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_duplicates_and_password(self):
        self.register()
        for changes in ({"email": "other@example.org"}, {"username": "other"}, {"password": "123"}):
            with self.subTest(changes=list(changes)):
                self.assertEqual(self.register(**changes).status_code, 400)
        self.assertEqual(self.register(username="unique", email="unique@example.org", password="123").status_code, 400)

    def test_tokens(self):
        user = self.make("CUSTOMER")
        tokens = self.token(user.username, self.password)
        self.assertEqual(set(tokens.data), {"access", "refresh"})
        res = self.client.post(self.base+"auth/token/refresh/", {"refresh": tokens.data["refresh"]})
        self.assertEqual(set(res.data), {"access"})
        self.assertEqual(self.token(user.username, "wrong").status_code, 401)
        user.is_active = False
        user.save()
        self.assertEqual(self.token(user.username, self.password).status_code, 401)

    def test_roles_and_patch(self):
        url = self.base+"admin/users/"
        customer = self.make("CUSTOMER")
        self.assertEqual(self.client.get(url).status_code, 401)
        for role, code in (("CUSTOMER", 403), ("MANAGER", 403), ("SUPER_ADMIN", 200)):
            if role != "CUSTOMER":
                self.make(role)
            self.client.credentials(HTTP_AUTHORIZATION="Bearer "+self.token(role,self.password).data["access"])
            res = self.client.get(url)
            self.assertEqual(res.status_code, code)
            self.assertNotIn(b'"password"', res.content)
            patch = self.client.patch(f"{url}{customer.pk}/", {"role":"MANAGER"}, format="json")
            self.assertEqual(patch.status_code, code)
        customer.refresh_from_db()
        self.assertTrue(customer.is_staff)
        self.assertEqual(len(customer.get_group_permissions()), 9)
        root = User.objects.get(role="SUPER_ADMIN")
        self.assertEqual(self.client.patch(f"{url}{root.pk}/", {"role":"CUSTOMER"}).status_code, 400)
        customer.role = "CUSTOMER"
        customer.save()
        self.assertFalse(customer.groups.filter(name="Manager").exists())

    def test_admin_cannot_disable_demote_or_delete_last_superadmin(self):
        root = self.make("SUPER_ADMIN")
        self.client.force_login(root)
        url = f"/admin/users/user/{root.pk}/"
        data = dict(username=root.username, phone=root.phone, email=root.email, role=root.role)
        for overrides in ({}, {"is_active": "on", "role": "CUSTOMER"}):
            response = self.client.post(url + "change/", data | overrides)
            self.assertContains(response, "Cần giữ ít nhất một Super Admin đang hoạt động.")
            root.refresh_from_db()
            self.assertTrue(root.is_active and root.is_superuser)
        self.assertEqual(self.client.post(url + "delete/", {"post": "yes"}).status_code, 403)
        self.assertTrue(User.objects.filter(pk=root.pk).exists())
