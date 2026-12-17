from django.test import TestCase
from django.urls import reverse

from core.testing import make_admin, make_donation, make_ngo, make_provider


class DashboardTests(TestCase):
    def test_each_role_gets_its_dashboard(self):
        make_provider("p")
        make_ngo("n")
        make_ngo("pend", status="PENDING")
        make_admin("a")
        expected = {"p": "Tomorrow", "n": "Food available now", "a": "Platform overview", "pend": "pending"}
        for user, text in expected.items():
            self.client.login(username=user, password="pw-12345!")
            resp = self.client.get(reverse("dashboard:home"))
            self.assertContains(resp, text, msg_prefix=user)
            self.client.logout()

    def test_anonymous_sees_landing_page(self):
        resp = self.client.get(reverse("dashboard:home"))
        self.assertContains(resp, "Cook what people will eat")
        self.assertNotContains(resp, "Provider@123")

    def test_provider_kpis_count_collected_donations_only(self):
        from dashboard.services import provider_data
        p = make_provider("p")
        make_donation(p, status="COLLECTED", name="done")
        make_donation(p, status="AVAILABLE", name="open")
        data = provider_data(p)
        self.assertEqual(data["kpis"]["meals_donated"], 40)
