import threading
from datetime import timedelta

from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from core.testing import make_donation, make_ngo, make_provider
from donation import services
from donation.models import Donation, DonationRequest

S = Donation.Status


class ClaimTests(TestCase):
    def setUp(self):
        self.p = make_provider()
        self.ngo1, self.ngo2 = make_ngo("n1"), make_ngo("n2")
        self.d = make_donation(self.p)

    def test_first_claim_wins_second_is_rejected(self):
        services.claim_donation(self.d.pk, self.ngo1)
        with self.assertRaises(services.AlreadyClaimed):
            services.claim_donation(self.d.pk, self.ngo2)
        self.d.refresh_from_db()
        self.assertEqual(self.d.status, S.REQUESTED)
        self.assertEqual(self.d.claimed_by, self.ngo1)
        self.assertEqual(DonationRequest.objects.filter(donation=self.d).count(), 1)

    def test_same_ngo_cannot_claim_twice(self):
        services.claim_donation(self.d.pk, self.ngo1)
        with self.assertRaises(services.AlreadyClaimed):
            services.claim_donation(self.d.pk, self.ngo1)

    def test_pending_ngo_cannot_claim(self):
        pending = make_ngo("pend", status="PENDING")
        with self.assertRaises(services.NotAllowed):
            services.claim_donation(self.d.pk, pending)
        self.d.refresh_from_db()
        self.assertEqual(self.d.status, S.AVAILABLE)

    def test_expired_food_cannot_be_claimed_and_is_marked_expired(self):
        stale = make_donation(self.p, hours=-1, name="old")
        with self.assertRaises(services.DonationExpired):
            services.claim_donation(stale.pk, self.ngo1)
        stale.refresh_from_db()
        self.assertEqual(stale.status, S.EXPIRED)

    def test_expired_food_hidden_from_listing_even_before_cleanup(self):
        make_donation(self.p, hours=-1, name="lapsed")  # still AVAILABLE in DB, but lapsed
        names = set(services.visible_to_ngos().values_list("item_name", flat=True))
        self.assertEqual(names, {"Surplus rice"})

    def test_expire_stale_covers_all_active_states_and_cancels_requests(self):
        req = make_donation(self.p, hours=1, name="req")
        services.claim_donation(req.pk, self.ngo1)
        Donation.objects.filter(pk=req.pk).update(safe_until=timezone.now() - timedelta(minutes=1))
        collected = make_donation(self.p, hours=-2, status=S.COLLECTED, name="done")
        self.assertEqual(services.expire_stale(), 1)
        req.refresh_from_db()
        self.assertEqual(req.status, S.EXPIRED)
        self.assertEqual(req.requests.get().status, DonationRequest.Status.CANCELLED)
        collected.refresh_from_db()
        self.assertEqual(collected.status, S.COLLECTED)  # completed donations are untouched

    def test_full_lifecycle(self):
        services.claim_donation(self.d.pk, self.ngo1, "on our way")
        services.respond(self.d.pk, self.p, accept=True)
        self.d.refresh_from_db()
        self.assertEqual(self.d.status, S.ACCEPTED)
        services.mark_collected(self.d.pk, self.p)
        self.d.refresh_from_db()
        self.assertEqual(self.d.status, S.COLLECTED)
        self.assertEqual(self.d.requests.get().status, DonationRequest.Status.ACCEPTED)

    def test_reject_reopens_for_other_ngos(self):
        services.claim_donation(self.d.pk, self.ngo1)
        services.respond(self.d.pk, self.p, accept=False)
        services.claim_donation(self.d.pk, self.ngo2)
        self.d.refresh_from_db()
        self.assertEqual(self.d.claimed_by, self.ngo2)

    def test_ngo_can_cancel_before_acceptance_only(self):
        services.claim_donation(self.d.pk, self.ngo1)
        with self.assertRaises(services.NotAllowed):
            services.cancel_request(self.d.pk, self.ngo2)  # not the claimant
        services.cancel_request(self.d.pk, self.ngo1)
        self.d.refresh_from_db()
        self.assertEqual(self.d.status, S.AVAILABLE)
        services.claim_donation(self.d.pk, self.ngo1)
        services.respond(self.d.pk, self.p, accept=True)
        with self.assertRaises(services.NotAllowed):
            services.cancel_request(self.d.pk, self.ngo1)

    def test_collect_requires_accepted_and_owner(self):
        with self.assertRaises(services.NotAllowed):
            services.mark_collected(self.d.pk, self.p)
        services.claim_donation(self.d.pk, self.ngo1)
        services.respond(self.d.pk, self.p, accept=True)
        with self.assertRaises(services.NotAllowed):
            services.mark_collected(self.d.pk, make_provider("intruder"))

    def test_other_provider_cannot_respond(self):
        services.claim_donation(self.d.pk, self.ngo1)
        with self.assertRaises(services.NotAllowed):
            services.respond(self.d.pk, make_provider("intruder"), accept=True)

    def test_http_flow_second_ngo_gets_error_message(self):
        self.client.login(username="n1", password="pw-12345!")
        self.client.post(reverse("donation:request", args=[self.d.pk]))
        self.client.logout()
        self.client.login(username="n2", password="pw-12345!")
        resp = self.client.post(reverse("donation:request", args=[self.d.pk]), follow=True)
        self.assertContains(resp, "already requested")
        self.d.refresh_from_db()
        self.assertEqual(self.d.claimed_by, self.ngo1)

    def test_ngo_cannot_view_someone_elses_claimed_donation(self):
        services.claim_donation(self.d.pk, self.ngo1)
        self.client.login(username="n2", password="pw-12345!")
        self.assertEqual(self.client.get(reverse("donation:detail", args=[self.d.pk])).status_code, 403)

    def test_browse_hides_expired(self):
        make_donation(self.p, hours=-1, name="lapsed")
        self.client.login(username="n1", password="pw-12345!")
        resp = self.client.get(reverse("donation:browse"))
        self.assertContains(resp, "Surplus rice")
        self.assertNotContains(resp, "lapsed")

    def test_provider_form_rejects_past_safe_until(self):
        from donation.forms import DonationForm
        past = (timezone.now() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        form = DonationForm(data={"item_name": "x", "quantity": "1", "unit": "kg", "estimated_meals": "2",
                                  "unit_cost": "1", "pickup_address": "a", "safe_until": past}, provider=self.p)
        self.assertFalse(form.is_valid())
        self.assertIn("safe_until", form.errors)


class ConcurrentClaimTests(TransactionTestCase):
    """Real threads racing for one donation (needs a DB that supports concurrent connections)."""

    def test_only_one_of_many_concurrent_claims_succeeds(self):
        if connection.vendor == "sqlite":
            self.skipTest("SQLite in-memory test DB cannot be shared between threads; runs on MySQL.")
        provider = make_provider()
        ngos = [make_ngo(f"race{i}") for i in range(6)]
        donation = make_donation(provider)
        barrier = threading.Barrier(len(ngos))
        results = []

        def worker(ngo):
            try:
                barrier.wait()
                services.claim_donation(donation.pk, ngo)
                results.append("ok")
            except services.AlreadyClaimed:
                results.append("lost")
            finally:
                close_old_connections()

        threads = [threading.Thread(target=worker, args=(n,)) for n in ngos]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(results.count("ok"), 1, results)
        self.assertEqual(results.count("lost"), len(ngos) - 1)
        self.assertEqual(DonationRequest.objects.filter(donation=donation).count(), 1)
        donation.refresh_from_db()
        self.assertEqual(donation.version, 1)
