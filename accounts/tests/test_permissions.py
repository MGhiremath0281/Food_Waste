from django.test import TestCase
from django.urls import reverse

from accounts.models import NGOProfile
from core.testing import make_admin, make_ngo, make_provider

PW = "pw-12345!"


class RolePermissionTests(TestCase):
    def setUp(self):
        self.prov = make_provider("prov")
        self.ngo = make_ngo("ngo")
        self.pending = make_ngo("pend", status="PENDING")
        self.admin = make_admin()

    def login(self, name):
        self.client.login(username=name, password=PW)

    def test_anonymous_redirected_to_login(self):
        for name in ["inventory:ingredient_list", "waste:log_list",
                     "prediction:predict", "donation:my_donations", "donation:browse", "accounts:user_list"]:
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 302, name)
            self.assertIn("/accounts/login/", resp["Location"], name)

    def test_provider_cannot_open_admin_or_ngo_pages(self):
        self.login("prov")
        for name in ["accounts:user_list", "accounts:ngo_list", "donation:browse", "donation:my_requests", "donation:all"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_ngo_cannot_open_provider_pages(self):
        self.login("ngo")
        for name in ["inventory:ingredient_list", "waste:log_list", "prediction:predict", "donation:my_donations"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_admin_cannot_use_provider_pages(self):
        self.login("boss")
        self.assertEqual(self.client.get(reverse("inventory:ingredient_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("accounts:user_list")).status_code, 200)

    def test_pending_ngo_is_redirected_away_from_browse(self):
        self.login("pend")
        resp = self.client.get(reverse("donation:browse"))
        self.assertRedirects(resp, reverse("dashboard:home"), fetch_redirect_response=False)

    def test_only_admin_can_approve_ngo(self):
        self.login("prov")
        url = reverse("accounts:ngo_decision", args=[self.pending.pk])
        self.assertEqual(self.client.post(url, {"action": "approve"}).status_code, 403)
        self.client.logout()
        self.login("boss")
        self.client.post(url, {"action": "approve"})
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.approval_status, NGOProfile.Approval.APPROVED)
        self.assertEqual(self.pending.approved_by, self.admin)

    def test_approval_requires_post(self):
        self.login("boss")
        self.assertEqual(self.client.get(reverse("accounts:ngo_decision", args=[self.pending.pk])).status_code, 405)

    def test_csrf_enforced(self):
        from django.test import Client
        c = Client(enforce_csrf_checks=True)
        c.login(username="boss", password=PW)
        resp = c.post(reverse("accounts:ngo_decision", args=[self.pending.pk]), {"action": "approve"})
        self.assertEqual(resp.status_code, 403)

    def test_admin_cannot_deactivate_self(self):
        self.login("boss")
        self.client.post(reverse("accounts:toggle_active", args=[self.admin.pk]))
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_registration_creates_pending_ngo(self):
        resp = self.client.post(reverse("accounts:register_ngo"), {
            "username": "newngo", "email": "n@example.com", "phone": "", "first_name": "", "last_name": "",
            "password1": "Str0ng-pass-99", "password2": "Str0ng-pass-99",
            "org_name": "New NGO", "registration_no": "R-1", "address": "x",
        })
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(NGOProfile.objects.get(user__username="newngo").approval_status, "PENDING")

    def test_login_page_and_health(self):
        self.assertEqual(self.client.get(reverse("accounts:login")).status_code, 200)
        self.assertEqual(self.client.get(reverse("health")).json(), {"status": "ok"})
