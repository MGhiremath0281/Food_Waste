"""Model training. Uses a TIME-BASED split (earliest ~80% of dates train, latest ~20% test)
and compares the Random Forest against the 7-day moving-average baseline."""
import json
import logging
import os
import tempfile
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from django.db import transaction
from django.utils import timezone
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from prediction.models import ConsumptionRecord, ModelRun

from .features import build_training_frame, design_matrix
from .predictor import _cache, artifact_path

log = logging.getLogger(__name__)
TRAIN_FRACTION = 0.8


class TrainingError(Exception):
    pass


def load_dataframe():
    rows = list(
        ConsumptionRecord.objects.values(
            "provider_id", "food_item_id", "meal_type", "date", "headcount",
            "is_holiday", "is_exam", "is_event", "consumed_qty", "is_synthetic",
        )
    )
    df = pd.DataFrame.from_records(rows)
    if not df.empty:
        df["consumed_qty"] = df["consumed_qty"].astype(float)
    return df


def _metrics(y_true, y_pred):
    return {
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "r2": float(r2_score(y_true, y_pred)),
    }


def train_model(n_estimators=200, min_rows=100, random_state=42):
    raw = load_dataframe()
    if raw.empty:
        raise TrainingError("There is no consumption data to train on.")
    includes_synthetic = bool(raw["is_synthetic"].any())
    frame = build_training_frame(raw)
    if len(frame) < min_rows:
        raise TrainingError(f"Only {len(frame)} usable rows (need at least {min_rows}).")

    dates = np.sort(frame["date"].unique())
    cutoff = dates[int(len(dates) * TRAIN_FRACTION)] if len(dates) > 1 else dates[0]
    train = frame[frame["date"] < cutoff]
    test = frame[frame["date"] >= cutoff]
    if len(train) < 50 or len(test) < 10:
        raise TrainingError("Not enough history for a train/test split by time.")

    item_ids = sorted(int(i) for i in frame["food_item_id"].unique())
    X_train, X_test = design_matrix(train, item_ids), design_matrix(test, item_ids)
    model = RandomForestRegressor(
        n_estimators=n_estimators, min_samples_leaf=2, n_jobs=2, random_state=random_state
    )
    model.fit(X_train, train["consumed_qty"])
    rf = _metrics(test["consumed_qty"], model.predict(X_test))
    base = _metrics(test["consumed_qty"], test["roll_7"])  # 7-day moving average

    path = artifact_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with transaction.atomic():
        run = ModelRun.objects.create(
            n_train=len(train), n_test=len(test),
            train_start=pd.Timestamp(train["date"].min()).date(),
            train_end=pd.Timestamp(train["date"].max()).date(),
            test_start=pd.Timestamp(test["date"].min()).date(),
            test_end=pd.Timestamp(test["date"].max()).date(),
            n_estimators=n_estimators,
            rf_mae=rf["mae"], rf_rmse=rf["rmse"], rf_r2=rf["r2"],
            base_mae=base["mae"], base_rmse=base["rmse"], base_r2=base["r2"],
            artifact_path=str(path), includes_synthetic=includes_synthetic,
        )
        bundle = {
            "model": model, "features": list(X_train.columns), "item_ids": item_ids,
            "trained_at": timezone.now().isoformat(), "model_run_id": run.pk,
            "includes_synthetic": includes_synthetic,
        }
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        os.close(fd)
        try:
            joblib.dump(bundle, tmp)
            os.replace(tmp, path)  # atomic swap so workers never read a half-written file
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        (Path(path.parent) / "metrics.json").write_text(
            json.dumps({"random_forest": rf, "moving_average_7d": base,
                        "n_train": len(train), "n_test": len(test),
                        "includes_synthetic": includes_synthetic}, indent=2)
        )
    _cache["key"] = None
    log.info("Trained model run %s: RF MAE %.3f vs baseline MAE %.3f", run.pk, rf["mae"], base["mae"])
    return run
