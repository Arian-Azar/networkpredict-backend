"""
Builds the feature matrix and target column from a preprocessed, single-
network DataFrame (Section 3 of the Week 2 brief).

Every feature here uses only information available at or before the
forecast origin timestamp t: lag features look strictly backward, rolling
statistics are trailing windows that include t but nothing after it, and
the target is bytes_total at t + horizon_intervals (i.e., in the future
relative to t). This is what keeps the pipeline leakage-free; splitting
(services/splitting.py) then keeps training/validation/test chronological
on top of that.

This module takes one network's DataFrame at a time, so "calculated
independently for each network" (Section 3) is satisfied by construction:
the caller (services/training.py) never concatenates DataFrames from
different networks before calling this function.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

LAG_INTERVALS = (1, 2, 3, 6)
ROLLING_MEAN_WINDOWS = (3, 6)
ROLLING_STD_WINDOWS = (6,)


@dataclass
class FeatureSet:
    dataframe: pd.DataFrame
    feature_columns: list[str]
    target_column: str
    rows_dropped_missing_history: int = 0
    optional_features_omitted: list[str] = field(default_factory=list)


def build_features(
    df: pd.DataFrame,
    horizon_intervals: int = 1,
    packets_available: bool = False,
    flows_available: bool = False,
    include_target: bool = True,
) -> FeatureSet:
    if df.empty:
        return FeatureSet(dataframe=df, feature_columns=[], target_column="target_bytes_total")

    work = df.copy()
    feature_columns: list[str] = []
    omitted: list[str] = []

    # The current reading is itself a legitimate feature (and doubles as the
    # Persistence Baseline's prediction - see services/persistence_baseline.py):
    # it is known at the forecast origin t, even though the target is at
    # t + horizon.
    work["bytes_total_current"] = work["bytes_total"]
    feature_columns.append("bytes_total_current")

    for lag in LAG_INTERVALS:
        column = f"bytes_total_lag_{lag}"
        work[column] = work["bytes_total"].shift(lag)
        feature_columns.append(column)

    for window in ROLLING_MEAN_WINDOWS:
        column = f"bytes_total_rolling_mean_{window}"
        work[column] = work["bytes_total"].rolling(window=window, min_periods=window).mean()
        feature_columns.append(column)

    for window in ROLLING_STD_WINDOWS:
        column = f"bytes_total_rolling_std_{window}"
        work[column] = work["bytes_total"].rolling(window=window, min_periods=window).std()
        feature_columns.append(column)

    if packets_available:
        work["packets_lag_1"] = work["packets"].shift(1)
        feature_columns.append("packets_lag_1")
    else:
        omitted.append("packets_lag_1")

    if flows_available:
        work["flows_lag_1"] = work["flows"].shift(1)
        feature_columns.append("flows_lag_1")
    else:
        omitted.append("flows_lag_1")

    # Temporal features. hour and day_of_week are cyclically encoded (sin/cos)
    # rather than kept as raw integers, since a raw 0-23/0-6 scale implies a
    # discontinuity between 23->0 and Sunday->Monday that the model would
    # otherwise have to learn around; is_weekend is kept as a plain binary flag.
    timestamps = work.index
    hours = timestamps.hour + timestamps.minute / 60.0
    day_of_week = timestamps.dayofweek

    work["hour_sin"] = np.sin(2 * math.pi * hours / 24.0)
    work["hour_cos"] = np.cos(2 * math.pi * hours / 24.0)
    work["dow_sin"] = np.sin(2 * math.pi * day_of_week / 7.0)
    work["dow_cos"] = np.cos(2 * math.pi * day_of_week / 7.0)
    work["is_weekend"] = (day_of_week >= 5).astype(int)
    feature_columns += ["hour_sin", "hour_cos", "dow_sin", "dow_cos", "is_weekend"]

    target_column = "target_bytes_total"
    required_columns = list(feature_columns)
    if include_target:
        work[target_column] = work["bytes_total"].shift(-horizon_intervals)
        required_columns.append(target_column)
    before = len(work)
    work = work.dropna(subset=required_columns)
    rows_dropped = before - len(work)

    return FeatureSet(
        dataframe=work,
        feature_columns=feature_columns,
        target_column=target_column,
        rows_dropped_missing_history=rows_dropped,
        optional_features_omitted=omitted,
    )
