"""Feature engineering shared by training and inference (so they can never drift apart).

Lag features are *row based* per (provider, item, meal) series:
    lag_1  = previous observation
    lag_7  = observation 7 rows back
    roll_7 = mean of the previous 7 observations   (this is also the moving-average baseline)
Only past rows are used, so there is no target leakage.
"""
import numpy as np
import pandas as pd

MEALS = ["BREAKFAST", "LUNCH", "SNACKS", "DINNER"]
FLAGS = ["is_holiday", "is_exam", "is_event"]
BASE_FEATURES = [
    "headcount", "is_holiday", "is_exam", "is_event",
    "dow", "is_weekend", "month", "day_of_month",
    "lag_1", "lag_7", "roll_7",
]
SERIES_KEY = ["provider_id", "food_item_id", "meal_type"]


def feature_columns(item_ids):
    return (
        BASE_FEATURES
        + [f"meal_{m}" for m in MEALS]
        + [f"item_{i}" for i in item_ids]
    )


def history_features(qtys):
    """(lag_1, lag_7, roll_7) from a chronological list of prior quantities (needs >= 7)."""
    arr = np.asarray(qtys, dtype=float)
    return float(arr[-1]), float(arr[-7]), float(arr[-7:].mean())


def add_calendar(df):
    dates = pd.to_datetime(df["date"])
    df = df.copy()
    df["dow"] = dates.dt.dayofweek
    df["is_weekend"] = (df["dow"] >= 5).astype(int)
    df["month"] = dates.dt.month
    df["day_of_month"] = dates.dt.day
    for flag in FLAGS:
        df[flag] = df[flag].astype(int)
    return df


def build_training_frame(df):
    """Attach lag features to a raw consumption frame and drop rows without enough history."""
    df = df.sort_values(SERIES_KEY + ["date"]).reset_index(drop=True).copy()
    df["date"] = pd.to_datetime(df["date"])
    grouped = df.groupby(SERIES_KEY)["consumed_qty"]
    df["lag_1"] = grouped.shift(1)
    df["lag_7"] = grouped.shift(7)
    df["roll_7"] = grouped.transform(lambda s: s.shift(1).rolling(7).mean())
    df = df.dropna(subset=["lag_1", "lag_7", "roll_7"]).reset_index(drop=True)
    return add_calendar(df)


def design_matrix(df, item_ids):
    """Numeric matrix with a fixed column order (one-hot meal and item)."""
    df = df.copy()
    if "dow" not in df.columns:
        df = add_calendar(df)
    for meal in MEALS:
        df[f"meal_{meal}"] = (df["meal_type"] == meal).astype(int)
    for item_id in item_ids:
        df[f"item_{item_id}"] = (df["food_item_id"] == item_id).astype(int)
    return df[feature_columns(item_ids)].astype(float)
