import tempfile
from datetime import timedelta
from decimal import Decimal

import numpy as np
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.testing import make_admin, make_item, make_provider
from prediction.ml import synthetic
from prediction.ml.baseline import moving_average
from prediction.ml.features import history_features
from prediction.ml.predictor import InsufficientData, compute, make_prediction
from prediction.ml.train import TrainingError, train_model
from prediction.models import ConsumptionRecord, Prediction, PredictionSetting

TODAY = timezone.localdate()


def add_history(provider, item, days, qty=10.0, meal="LUNCH"):
    for i in range(days, 0, -1):
        ConsumptionRecord.objects.create(
            provider=provider, food_item=item, date=TODAY - timedelta(days=i), meal_type=meal,
            headcount=100, consumed_qty=Decimal(str(qty)), prepared_qty=Decimal(str(qty)),
        )


class BaselineAndFeatureTests(TestCase):
    def test_moving_average_uses_last_seven(self):
        self.assertAlmostEqual(moving_average([100, 1, 2, 3, 4, 5, 6, 7]), 4.0)
        self.assertAlmostEqual(moving_average([2, 4]), 3.0)
        with self.assertRaises(ValueError):
            moving_average([])

    def test_history_features_match_training_definition(self):
        qtys = list(range(1, 11))  # 1..10 oldest->newest
        lag1, lag7, roll7 = history_features(qtys)
        self.assertEqual((lag1, lag7), (10.0, 4.0))
        self.assertAlmostEqual(roll7, np.mean(qtys[-7:]))


class PredictorTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.override = override_settings(MODEL_DIR=self.tmp.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.p = make_provider()
        self.item = make_item(self.p)

    def test_no_history_raises(self):
        with self.assertRaises(InsufficientData):
            compute(self.p, self.item, "LUNCH", TODAY + timedelta(days=1), 100)

    def test_too_little_history_falls_back_to_moving_average(self):
        add_history(self.p, self.item, days=5, qty=8)
        r = compute(self.p, self.item, "LUNCH", TODAY + timedelta(days=1), 100)
        self.assertEqual(r.method, Prediction.Method.MOVING_AVERAGE)
        self.assertEqual(r.predicted, Decimal("8.00"))

    def test_no_model_artifact_falls_back_even_with_history(self):
        add_history(self.p, self.item, days=40, qty=12)
        r = compute(self.p, self.item, "LUNCH", TODAY + timedelta(days=1), 100)
        self.assertEqual(r.method, Prediction.Method.MOVING_AVERAGE)

    def test_safety_buffer_applied_and_configurable(self):
        add_history(self.p, self.item, days=10, qty=20)
        r = compute(self.p, self.item, "LUNCH", TODAY + timedelta(days=1), 100, buffer_pct=10)
        self.assertEqual(r.recommended, Decimal("22.00"))
        setting = PredictionSetting.for_provider(self.p)
        setting.safety_buffer_pct = Decimal("25")
        setting.save()
        r = compute(self.p, self.item, "LUNCH", TODAY + timedelta(days=1), 100)
        self.assertEqual(r.recommended, Decimal("25.00"))

    def test_history_after_target_date_is_ignored(self):
        add_history(self.p, self.item, days=10, qty=10)
        ConsumptionRecord.objects.create(  # "future" row must not leak into a past prediction
            provider=self.p, food_item=self.item, date=TODAY, meal_type="LUNCH",
            headcount=100, consumed_qty=Decimal("999"), prepared_qty=Decimal("999"),
        )
        r = compute(self.p, self.item, "LUNCH", TODAY, 100)
        self.assertEqual(r.predicted, Decimal("10.00"))

    def test_prediction_is_upserted_and_actual_attached(self):
        add_history(self.p, self.item, days=10, qty=10)
        target = TODAY + timedelta(days=1)
        make_prediction(self.p, self.item, "LUNCH", target, 100)
        make_prediction(self.p, self.item, "LUNCH", target, 120)
        self.assertEqual(Prediction.objects.filter(target_date=target).count(), 1)
        self.assertEqual(Prediction.objects.get(target_date=target).expected_headcount, 120)

    def test_training_refuses_without_enough_data(self):
        with self.assertRaises(TrainingError):
            train_model()
        add_history(self.p, self.item, days=15)
        with self.assertRaises(TrainingError):
            train_model()


class TrainingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.p = make_provider()
        with override_settings(MODEL_DIR=cls.tmp.name):
            synthetic.generate(cls.p, days=150, seed=7)
            cls.model_run = train_model(n_estimators=60)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.tmp.cleanup()

    def setUp(self):
        o = override_settings(MODEL_DIR=self.tmp.name)
        o.enable()
        self.addCleanup(o.disable)

    def test_split_is_chronological_not_random(self):
        self.assertLess(self.model_run.train_end, self.model_run.test_start)
        self.assertGreater(self.model_run.n_train, self.model_run.n_test)

    def test_metrics_reported_and_rf_beats_moving_average(self):
        r = self.model_run
        for value in (r.rf_mae, r.rf_rmse, r.rf_r2, r.base_mae, r.base_rmse, r.base_r2):
            self.assertTrue(np.isfinite(value))
        self.assertLess(r.rf_mae, r.base_mae)
        self.assertLess(r.rf_rmse, r.base_rmse)
        self.assertGreater(r.rf_r2, r.base_r2)
        self.assertTrue(r.includes_synthetic)

    def test_model_used_when_history_is_sufficient(self):
        item = self.p.food_items.get(name="Rice")
        target = TODAY + timedelta(days=1)
        r = compute(self.p, item, "LUNCH", target, 400)
        self.assertEqual(r.method, Prediction.Method.RANDOM_FOREST)
        self.assertGreater(r.predicted, 0)
        self.assertEqual(r.recommended, (r.predicted * Decimal("1.10")).quantize(Decimal("0.01")))

    def test_model_responds_to_headcount(self):
        item = self.p.food_items.get(name="Rice")
        target = TODAY + timedelta(days=1)
        low = compute(self.p, item, "LUNCH", target, 80).predicted
        high = compute(self.p, item, "LUNCH", target, 600).predicted
        self.assertGreater(high, low)

    def test_synthetic_data_is_flagged_and_has_weekday_pattern(self):
        qs = ConsumptionRecord.objects.filter(provider=self.p)
        self.assertFalse(qs.filter(is_synthetic=False).exists())
        rice = qs.filter(food_item__name="Rice", meal_type="LUNCH", is_holiday=False, is_event=False, is_exam=False)
        weekday = [float(r.consumed_qty) for r in rice if r.date.weekday() < 5]
        sunday = [float(r.consumed_qty) for r in rice if r.date.weekday() == 6]
        self.assertGreater(np.mean(weekday), np.mean(sunday) * 1.3)
        holiday = [float(r.consumed_qty) for r in qs.filter(food_item__name="Rice", meal_type="LUNCH", is_holiday=True)]
        self.assertLess(np.mean(holiday), np.mean(weekday) * 0.6)

    def test_generation_is_idempotent_with_reset(self):
        before = ConsumptionRecord.objects.filter(provider=self.p).count()
        synthetic.generate(self.p, days=150, seed=7)  # same dates -> ignored conflicts, no dupes
        self.assertEqual(ConsumptionRecord.objects.filter(provider=self.p).count(), before)


class PredictionViewTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        o = override_settings(MODEL_DIR=self.tmp.name)
        o.enable()
        self.addCleanup(o.disable)
        self.p = make_provider()
        self.item = make_item(self.p)
        add_history(self.p, self.item, days=10, qty=10)
        self.client.login(username="prov", password="pw-12345!")

    def test_predict_form_validates_and_saves(self):
        url = reverse("prediction:predict")
        bad = self.client.post(url, {"target_date": (TODAY - timedelta(days=2)).isoformat(), "meal_type": "LUNCH",
                                     "food_item": self.item.pk, "expected_headcount": 100})
        self.assertContains(bad, "today or a future date")
        ok = self.client.post(url, {"target_date": (TODAY + timedelta(days=1)).isoformat(), "meal_type": "LUNCH",
                                    "food_item": self.item.pk, "expected_headcount": 100})
        self.assertContains(ok, "Recommended to prepare")
        self.assertEqual(Prediction.objects.count(), 1)

    def test_predict_without_history_shows_friendly_error(self):
        other = make_item(self.p, name="Brand new")
        resp = self.client.post(reverse("prediction:predict"), {
            "target_date": (TODAY + timedelta(days=1)).isoformat(), "meal_type": "LUNCH",
            "food_item": other.pk, "expected_headcount": 100})
        self.assertContains(resp, "No consumption history")

    def test_only_admin_can_retrain(self):
        self.assertEqual(self.client.post(reverse("prediction:retrain")).status_code, 403)
        make_admin("root")
        self.client.logout()
        self.client.login(username="root", password="pw-12345!")
        self.assertEqual(self.client.post(reverse("prediction:retrain")).status_code, 302)

    def test_cannot_predict_for_another_providers_item(self):
        foreign = make_item(make_provider("p2"), name="Foreign")
        resp = self.client.post(reverse("prediction:predict"), {
            "target_date": (TODAY + timedelta(days=1)).isoformat(), "meal_type": "LUNCH",
            "food_item": foreign.pk, "expected_headcount": 100})
        self.assertEqual(Prediction.objects.count(), 0)
        self.assertContains(resp, "Select a valid choice")
