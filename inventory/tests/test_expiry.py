from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.testing import make_provider
from inventory import services
from inventory.forms import IngredientForm
from inventory.models import Ingredient

TODAY = timezone.localdate()


def ing(provider, name, expires_in, qty="5", low="1", bought=-3):
    return Ingredient.objects.create(
        provider=provider, name=name, quantity=Decimal(qty), unit="kg", cost_per_unit=Decimal("10"),
        purchase_date=TODAY + timedelta(days=bought), expiry_date=TODAY + timedelta(days=expires_in),
        low_stock_threshold=Decimal(low),
    )


class ExpiryTests(TestCase):
    def setUp(self):
        self.p = make_provider()

    def test_expiring_window_boundaries(self):
        ing(self.p, "today", 0)
        ing(self.p, "edge", 3)
        ing(self.p, "outside", 4)
        ing(self.p, "expired", -1)
        names = set(services.expiring_soon(self.p, 3).values_list("name", flat=True))
        self.assertEqual(names, {"today", "edge"})

    def test_expired_listed_separately_and_empty_stock_ignored(self):
        ing(self.p, "old", -2)
        ing(self.p, "gone", -2, qty="0")
        ing(self.p, "empty_soon", 1, qty="0")
        self.assertEqual(list(services.expired(self.p).values_list("name", flat=True)), ["old"])
        self.assertEqual(services.expiring_soon(self.p, 3).count(), 0)

    def test_fefo_orders_by_earliest_expiry_then_purchase(self):
        ing(self.p, "late", 10)
        ing(self.p, "soon", 1)
        ing(self.p, "soon_older_batch", 1, bought=-10)
        ing(self.p, "expired", -1)
        order = list(services.fefo_order(self.p).values_list("name", flat=True))
        self.assertEqual(order, ["soon_older_batch", "soon", "late"])

    def test_low_stock_at_or_below_threshold(self):
        ing(self.p, "low", 30, qty="2", low="2")
        ing(self.p, "ok", 30, qty="3", low="2")
        self.assertEqual(list(services.low_stock(self.p).values_list("name", flat=True)), ["low"])

    def test_usage_suggestions_mention_fefo(self):
        ing(self.p, "Milk", 1)
        texts = [s["text"] for s in services.usage_suggestions(self.p, 3)]
        self.assertTrue(any("Milk" in t and "FEFO" in t for t in texts))

    def test_other_providers_stock_is_not_included(self):
        other = make_provider("other")
        ing(other, "theirs", 1)
        self.assertEqual(services.expiring_soon(self.p, 3).count(), 0)

    def test_form_rejects_expiry_before_purchase(self):
        form = IngredientForm(data={
            "name": "x", "quantity": "1", "unit": "kg", "cost_per_unit": "1",
            "purchase_date": TODAY.isoformat(), "expiry_date": (TODAY - timedelta(days=1)).isoformat(),
            "low_stock_threshold": "0",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("expiry_date", form.errors)

    def test_form_rejects_negative_quantity(self):
        form = IngredientForm(data={
            "name": "x", "quantity": "-1", "unit": "kg", "cost_per_unit": "1",
            "purchase_date": TODAY.isoformat(), "expiry_date": TODAY.isoformat(), "low_stock_threshold": "0",
        })
        self.assertFalse(form.is_valid())

    def test_model_flags(self):
        item = ing(self.p, "flags", 2, qty="1", low="1")
        self.assertTrue(item.is_low_stock)
        self.assertTrue(item.is_expiring_within(3))
        self.assertFalse(item.is_expired)


class InventoryViewPermissionTests(TestCase):
    def test_provider_cannot_edit_other_providers_ingredient(self):
        a, b = make_provider("a"), make_provider("b")
        item = ing(b, "secret", 5)
        self.client.login(username="a", password="pw-12345!")
        self.assertEqual(self.client.get(reverse("inventory:ingredient_update", args=[item.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("inventory:ingredient_delete", args=[item.pk])).status_code, 404)
        self.assertTrue(Ingredient.objects.filter(pk=item.pk).exists())
