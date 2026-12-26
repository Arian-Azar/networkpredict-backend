from datetime import datetime, timedelta, timezone

import pandas as pd
from django.test import SimpleTestCase

from apps.ml_pipeline.services.feature_engineering import build_features


def _hourly_frame(n: int, start=None):
    start = start or datetime(2026, 1, 5, 0, 0, tzinfo=timezone.utc)  # a Monday
    columns = ["timestamp", "bytes_in", "bytes_out", "bytes_total", "packets", "flows"]
    if n == 0:
        df = pd.DataFrame(columns=columns)
    else:
        rows = []
        for i in range(n):
            ts = start + timedelta(hours=i)
            rows.append(
                {
                    "timestamp": ts,
                    "bytes_in": 100 + i,
                    "bytes_out": 100 + i,
                    "bytes_total": 200 + 2 * i,
                    "packets": 10 + i,
                    "flows": 1 + i,
                }
            )
        df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    return df.set_index("timestamp")


class FeatureEngineeringTests(SimpleTestCase):
    def test_lag_and_rolling_columns_are_present(self):
        df = _hourly_frame(20)
        feature_set = build_features(df, packets_available=True, flows_available=True)
        for column in (
            "bytes_total_lag_1",
            "bytes_total_lag_2",
            "bytes_total_lag_3",
            "bytes_total_lag_6",
            "bytes_total_rolling_mean_3",
            "bytes_total_rolling_mean_6",
            "bytes_total_rolling_std_6",
            "packets_lag_1",
            "flows_lag_1",
        ):
            self.assertIn(column, feature_set.feature_columns)

    def test_optional_features_omitted_when_unavailable(self):
        df = _hourly_frame(20)
        feature_set = build_features(df, packets_available=False, flows_available=False)
        self.assertNotIn("packets_lag_1", feature_set.feature_columns)
        self.assertNotIn("flows_lag_1", feature_set.feature_columns)
        self.assertEqual(set(feature_set.optional_features_omitted), {"packets_lag_1", "flows_lag_1"})

    def test_lag_1_matches_previous_row(self):
        df = _hourly_frame(10)
        feature_set = build_features(df, packets_available=True, flows_available=True)
        result = feature_set.dataframe
        # bytes_total increases by 2 each hour; lag_1 must be exactly 2 less than the current value.
        self.assertTrue((result["bytes_total_current"] - result["bytes_total_lag_1"] == 2).all())

    def test_target_is_shifted_forward_not_backward(self):
        df = _hourly_frame(10)
        feature_set = build_features(df, horizon_intervals=1, packets_available=True, flows_available=True)
        result = feature_set.dataframe
        # target at row t must equal bytes_total at t+1, i.e. 2 more than the current value.
        self.assertTrue((result[feature_set.target_column] - result["bytes_total_current"] == 2).all())

    def test_rows_without_full_history_or_future_target_are_dropped(self):
        df = _hourly_frame(10)
        feature_set = build_features(df, horizon_intervals=1, packets_available=True, flows_available=True)
        # 6 rows lost to the longest lag/rolling window, 1 row lost to the shifted target.
        self.assertEqual(feature_set.rows_dropped_missing_history, 7)
        self.assertEqual(len(feature_set.dataframe), 10 - 7)

    def test_cyclical_encoding_is_bounded(self):
        df = _hourly_frame(20)
        feature_set = build_features(df, packets_available=True, flows_available=True)
        result = feature_set.dataframe
        for column in ("hour_sin", "hour_cos", "dow_sin", "dow_cos"):
            self.assertTrue((result[column] <= 1.0).all())
            self.assertTrue((result[column] >= -1.0).all())

    def test_is_weekend_flag_matches_calendar(self):
        # Start on a Saturday so some weekend rows exist.
        saturday = datetime(2026, 1, 10, 0, 0, tzinfo=timezone.utc)
        df = _hourly_frame(48, start=saturday)
        feature_set = build_features(df, packets_available=True, flows_available=True)
        result = feature_set.dataframe
        expected = result.index.dayofweek >= 5
        self.assertTrue((result["is_weekend"].astype(bool) == expected).all())

    def test_empty_input_returns_empty_feature_set(self):
        df = _hourly_frame(0)
        feature_set = build_features(df)
        self.assertEqual(len(feature_set.dataframe), 0)
