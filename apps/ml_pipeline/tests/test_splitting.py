from datetime import datetime, timedelta, timezone

import pandas as pd
from django.test import SimpleTestCase

from apps.ml_pipeline.services.splitting import InsufficientDataError, chronological_split


def _sequential_frame(n: int) -> pd.DataFrame:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    index = [start + timedelta(hours=i) for i in range(n)]
    return pd.DataFrame({"value": range(n)}, index=pd.DatetimeIndex(index, name="timestamp"))


class ChronologicalSplitTests(SimpleTestCase):
    def test_splits_are_strictly_chronological(self):
        df = _sequential_frame(100)
        train_df, val_df, test_df, _ = chronological_split(df)
        self.assertLess(train_df.index.max(), val_df.index.min())
        self.assertLess(val_df.index.max(), test_df.index.min())

    def test_split_proportions_are_approximately_70_15_15(self):
        df = _sequential_frame(1000)
        train_df, val_df, test_df, boundaries = chronological_split(df)
        self.assertAlmostEqual(len(train_df) / 1000, 0.70, delta=0.01)
        self.assertAlmostEqual(len(val_df) / 1000, 0.15, delta=0.01)
        self.assertAlmostEqual(len(test_df) / 1000, 0.15, delta=0.01)
        self.assertEqual(boundaries["train_rows"] + boundaries["validation_rows"] + boundaries["test_rows"], 1000)

    def test_no_shuffling_row_order_is_preserved(self):
        df = _sequential_frame(100)
        train_df, _, _, _ = chronological_split(df)
        self.assertTrue(train_df["value"].is_monotonic_increasing)

    def test_insufficient_data_raises(self):
        df = _sequential_frame(10)  # far too few rows once split 70/15/15
        with self.assertRaises(InsufficientDataError):
            chronological_split(df)

    def test_empty_dataframe_raises(self):
        with self.assertRaises(InsufficientDataError):
            chronological_split(_sequential_frame(0))
