"""Inference: Random Forest when a model exists and there is enough history, otherwise the
7-day moving average. Also applies the configurable safety buffer."""
import logging
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import joblib
import pandas as pd
from django.conf import settings

from prediction.models import ConsumptionRecord, ModelRun, Prediction, PredictionSetting

from .baseline import moving_average
from .features import design_matrix, history_features

log = logging.getLogger(__name__)
CENT = Decimal("0.01")
_cache = {"key": None, "bundle": None}


class InsufficientData(Exception):
    """No history at all for this item + meal, so nothing can be predicted."""


@dataclass
class Result:
    predicted: Decimal
    recommended: Decimal
    buffer_pct: Decimal
    method: str
    history_count: int


def artifact_path():
    return Path(settings.MODEL_DIR) / "demand_model.joblib"


def load_bundle():
    path = artifact_path()
    if not path.exists():
        return None
    key = (str(path), path.stat().st_mtime_ns)
    if _cache["key"] != key:
        try:
            _cache["bundle"] = joblib.load(path)
            _cache["key"] = key
        except Exception:  # noqa: BLE001 - a corrupt artifact must not break the site
            log.exception("Could not load model artifact; falling back to moving average")
            return None
    return _cache["bundle"]


def _q(value):
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def history_for(provider, food_item, meal_type, before_date, limit=30):
    rows = (
        ConsumptionRecord.objects.filter(
            provider=provider, food_item=food_item, meal_type=meal_type, date__lt=before_date
        )
        .order_by("-date")
        .values_list("consumed_qty", flat=True)[:limit]
    )
    return [float(x) for x in reversed(list(rows))]


def predict_quantity(provider, food_item, meal_type, target_date, headcount,
                     is_holiday=False, is_exam=False, is_event=False, min_history=None):
    """Return (predicted_qty: float, method, n_history)."""
    if min_history is None:
        min_history = PredictionSetting.for_provider(provider).min_history_days
    history = history_for(provider, food_item, meal_type, target_date)
    if not history:
        raise InsufficientData(
            f"No consumption history for {food_item.name} / {meal_type.title()} yet."
        )
    bundle = load_bundle()
    if bundle is None or len(history) < max(min_history, 7):
        return moving_average(history, 7), Prediction.Method.MOVING_AVERAGE, len(history)

    lag_1, lag_7, roll_7 = history_features(history)
    row = pd.DataFrame(
        [{
            "food_item_id": food_item.pk, "meal_type": meal_type, "date": target_date,
            "headcount": headcount, "is_holiday": is_holiday, "is_exam": is_exam,
            "is_event": is_event, "lag_1": lag_1, "lag_7": lag_7, "roll_7": roll_7,
        }]
    )
    X = design_matrix(row, bundle["item_ids"])[bundle["features"]]
    value = float(bundle["model"].predict(X)[0])
    return max(value, 0.0), Prediction.Method.RANDOM_FOREST, len(history)


def compute(provider, food_item, meal_type, target_date, headcount,
            is_holiday=False, is_exam=False, is_event=False, buffer_pct=None):
    setting = PredictionSetting.for_provider(provider)
    buffer_pct = Decimal(str(setting.safety_buffer_pct if buffer_pct is None else buffer_pct))
    value, method, n_hist = predict_quantity(
        provider, food_item, meal_type, target_date, headcount,
        is_holiday, is_exam, is_event, min_history=setting.min_history_days,
    )
    predicted = _q(value)
    recommended = _q(predicted * (Decimal("1") + buffer_pct / Decimal("100")))
    return Result(predicted, recommended, buffer_pct, method, n_hist)


def make_prediction(provider, food_item, meal_type, target_date, headcount,
                    is_holiday=False, is_exam=False, is_event=False, buffer_pct=None):
    """Compute and persist (upsert) the prediction; returns the Prediction row."""
    result = compute(provider, food_item, meal_type, target_date, headcount,
                     is_holiday, is_exam, is_event, buffer_pct)
    bundle = load_bundle() if result.method == Prediction.Method.RANDOM_FOREST else None
    run = ModelRun.objects.filter(pk=bundle["model_run_id"]).first() if bundle else None
    actual = (
        ConsumptionRecord.objects.filter(
            provider=provider, food_item=food_item, date=target_date, meal_type=meal_type
        )
        .values_list("consumed_qty", flat=True)
        .first()
    )
    prediction, _ = Prediction.objects.update_or_create(
        provider=provider, food_item=food_item, target_date=target_date, meal_type=meal_type,
        defaults=dict(
            expected_headcount=headcount, is_holiday=is_holiday, is_exam=is_exam, is_event=is_event,
            predicted_qty=result.predicted, buffer_pct=result.buffer_pct,
            recommended_qty=result.recommended, method=result.method, model_run=run,
            actual_qty=actual,
        ),
    )
    return prediction
