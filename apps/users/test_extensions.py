from rest_framework.test import APITestCase
from apps.users.models import User


class AccountExtensions(APITestCase):
    def test_profile_password_and_logout(self):
        pw = "Valid-Login093!"
        user = User.objects.create_user("lan","lan@example.org",pw,phone="090")
        tokens = self.client.post("/api/v1/auth/token/",{"username":"lan","password":pw}).data
        self.client.credentials(HTTP_AUTHORIZATION="Bearer "+tokens["access"])
        res = self.client.patch("/api/v1/auth/me/",{"phone":"091","role":"SUPER_ADMIN"},format="json")
        self.assertEqual(res.data["role"],"CUSTOMER")
        self.assertEqual(self.client.get("/api/v1/auth/me/").data["phone"],"091")
        self.assertEqual(self.client.post("/api/v1/auth/change-password/",{"old_password":pw,"new_password":"123"}).status_code,400)
        self.assertEqual(self.client.post("/api/v1/auth/logout/",{"refresh":tokens["refresh"]}).status_code,204)
        self.assertEqual(self.client.post("/api/v1/auth/token/refresh/",{"refresh":tokens["refresh"]}).status_code,401)
        self.assertEqual(self.client.post("/api/v1/auth/change-password/",{"old_password":pw,"new_password":"Changed-Lan!2993"}).status_code,204)
        user.refresh_from_db()
        self.assertTrue(user.check_password("Changed-Lan!2993"))

    def test_activation_and_filter(self):
        root = User.objects.create_superuser("root","root@test.org","rootpw",phone="090")
        customer = User.objects.create_user("lan","lan@test.org",phone="091")
        self.client.force_authenticate(root)
        url="/api/v1/admin/users/"
        for flag in [False,True]:
            self.assertEqual(self.client.patch(f"{url}{customer.pk}/",{"is_active":flag},format="json").data["is_active"],flag)
        self.assertEqual(self.client.patch(f"{url}{root.pk}/",{"is_active":False},format="json").status_code,400)
        self.assertEqual(len(self.client.get(url,{"role":"CUSTOMER","search":"lan@test"}).data),1)

    def test_admin_change_form_preserves_last_active_superadmin(self):
        root = User.objects.create_superuser("chief", "chief@example.org", "a-secret", phone="090")
        self.client.force_login(root)
        url = f"/admin/users/user/{root.pk}/change/"
        data = {"username": root.username, "email": root.email, "phone": "093",
                "role": "CUSTOMER", "is_active": "on", "_save": "Save"}
        response = self.client.post(url, data)
        self.assertContains(response, "Cần giữ ít nhất một Super Admin đang hoạt động.")
        root.refresh_from_db()
        self.assertTrue(root.is_superuser)
        data["role"] = "SUPER_ADMIN"
        self.assertEqual(self.client.post(url, data).status_code, 302)
        root.refresh_from_db()
        self.assertEqual(root.phone, "093")
