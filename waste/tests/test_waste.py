from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.testing import make_item, make_provider
from prediction.models import ConsumptionRecord, Prediction
from waste import services
from waste.forms import WasteLogForm
from waste.models import WasteLog

TODAY = timezone.localdate()


def payload(item, **kw):
    data = {"date": TODAY.isoformat(), "meal_type": "LUNCH", "food_item": item.pk, "headcount": 100,
            "prepared_qty": "20", "consumed_qty": "15", "leftover_qty": "", "donated_qty": "2"}
    data.update(kw)
    return data


class WasteTests(TestCase):
    def setUp(self):
        self.p = make_provider()
        self.item = make_item(self.p, cost="10")

    def test_leftover_autofilled_and_wasted_computed(self):
        form = WasteLogForm(payload(self.item), provider=self.p)
        self.assertTrue(form.is_valid(), form.errors)
        log = form.save(commit=False)
        log.provider = self.p
        log.save()
        self.assertEqual(log.leftover_qty, Decimal("5"))
        self.assertEqual(log.wasted_qty, Decimal("3"))
        self.assertEqual(log.wasted_cost, Decimal("30"))

    def test_rejects_consumed_over_prepared_and_donation_over_leftover(self):
        self.assertFalse(WasteLogForm(payload(self.item, consumed_qty="25"), provider=self.p).is_valid())
        self.assertFalse(WasteLogForm(payload(self.item, donated_qty="9"), provider=self.p).is_valid())

    def test_rejects_future_date_and_duplicates(self):
        future = (TODAY + timedelta(days=1)).isoformat()
        self.assertFalse(WasteLogForm(payload(self.item, date=future), provider=self.p).is_valid())
        self.client.login(username="prov", password="pw-12345!")
        self.client.post(reverse("waste:log_create"), payload(self.item))
        form = WasteLogForm(payload(self.item), provider=self.p)
        self.assertFalse(form.is_valid())

    def test_item_from_other_provider_rejected(self):
        other_item = make_item(make_provider("o"), name="Other")
        self.assertFalse(WasteLogForm(payload(other_item), provider=self.p).is_valid())

    def test_saving_feeds_training_data_and_fills_prediction_actual(self):
        Prediction.objects.create(
            provider=self.p, food_item=self.item, target_date=TODAY, meal_type="LUNCH", expected_headcount=100,
            predicted_qty=14, buffer_pct=10, recommended_qty=15.4, method="MOVING_AVERAGE",
        )
        self.client.login(username="prov", password="pw-12345!")
        resp = self.client.post(reverse("waste:log_create"), payload(self.item))
        self.assertEqual(resp.status_code, 302)
        rec = ConsumptionRecord.objects.get(provider=self.p, food_item=self.item, date=TODAY)
        self.assertEqual(rec.consumed_qty, Decimal("15"))
        self.assertEqual(Prediction.objects.get(target_date=TODAY).actual_qty, Decimal("15"))

    def test_reports_and_top_wasted(self):
        for qty, name in (("5", "Rice"), ("1", "Dal")):
            item = self.item if name == "Rice" else make_item(self.p, name="Dal", cost="100")
            WasteLog.objects.create(
                provider=self.p, food_item=item, date=TODAY, meal_type="LUNCH", headcount=10,
                prepared_qty=10, consumed_qty=10 - Decimal(qty), leftover_qty=Decimal(qty), unit_cost=item.cost_per_unit,
            )
        top = services.top_wasted(self.p, TODAY, TODAY)
        self.assertEqual([r["food_item__name"] for r in top], ["Dal", "Rice"])  # 100 > 50 by cost
        monthly = services.monthly_report(self.p, TODAY.year, TODAY.month)
        self.assertEqual(monthly["totals"]["wasted_cost"], Decimal("150"))
        self.client.login(username="prov", password="pw-12345!")
        self.assertEqual(self.client.get(reverse("waste:reports")).status_code, 200)
        self.assertEqual(self.client.get(reverse("waste:reports") + "?mode=daily").status_code, 200)
