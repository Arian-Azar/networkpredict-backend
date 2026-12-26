from datetime import datetime, timedelta, timezone

import pandas as pd
from django.test import SimpleTestCase

from apps.ml_pipeline.services.preprocessing import preprocess


def _frame(rows):
    columns = ["timestamp", "bytes_in", "bytes_out", "bytes_total", "packets", "flows"]
    df = pd.DataFrame(rows, columns=columns) if rows else pd.DataFrame(columns=columns)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    return df.set_index("timestamp")


class PreprocessingTests(SimpleTestCase):
    def test_empty_input_is_handled(self):
        df = _frame([])
        cleaned, stats = preprocess(df)
        self.assertEqual(stats.input_rows, 0)
        self.assertEqual(stats.output_rows, 0)

    def test_negative_values_are_dropped_and_counted(self):
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        df = _frame(
            [
                {"timestamp": base, "bytes_in": 100, "bytes_out": 100, "bytes_total": 200, "packets": 1, "flows": 1},
                {"timestamp": base + timedelta(hours=1), "bytes_in": -5, "bytes_out": 100, "bytes_total": 95, "packets": 1, "flows": 1},
            ]
        )
        cleaned, stats = preprocess(df)
        self.assertEqual(stats.negative_value_rows_dropped, 1)
        self.assertEqual(len(cleaned), 1)

    def test_irregular_gap_is_reported_not_dropped(self):
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        df = _frame(
            [
                {"timestamp": base, "bytes_in": 100, "bytes_out": 100, "bytes_total": 200, "packets": 1, "flows": 1},
                {"timestamp": base + timedelta(hours=1), "bytes_in": 100, "bytes_out": 100, "bytes_total": 200, "packets": 1, "flows": 1},
                {"timestamp": base + timedelta(hours=3), "bytes_in": 100, "bytes_out": 100, "bytes_total": 200, "packets": 1, "flows": 1},
            ]
        )
        cleaned, stats = preprocess(df)
        self.assertEqual(len(cleaned), 3)  # nothing dropped for the gap itself
        self.assertEqual(stats.irregular_gap_count, 1)
        self.assertAlmostEqual(stats.expected_interval_seconds, 3600.0)

    def test_dtype_conversion_handles_non_numeric_strings(self):
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        df = _frame(
            [{"timestamp": base, "bytes_in": "100", "bytes_out": "100", "bytes_total": "200", "packets": "oops", "flows": "1"}]
        )
        cleaned, stats = preprocess(df)
        self.assertTrue(pd.isna(cleaned["packets"].iloc[0]))
        self.assertEqual(cleaned["bytes_in"].iloc[0], 100)
