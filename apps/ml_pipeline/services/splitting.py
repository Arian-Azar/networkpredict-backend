"""
Chronological 70/15/15 train/validation/test splitting (Section 5 of the
Week 2 brief). No shuffling: the split points are purely positional on a
dataframe already ordered by time, so a later split is always strictly
later in time than every earlier one.
"""

from __future__ import annotations

import pandas as pd

TRAIN_FRACTION = 0.70
VALIDATION_FRACTION = 0.15
# TEST_FRACTION is the remainder (0.15), not restated as a constant.

MIN_ROWS_PER_SPLIT = 10


class InsufficientDataError(Exception):
    """Raised when there is not enough history to form three usable splits."""


def chronological_split(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    if df.empty:
        raise InsufficientDataError("No rows available to split.")

    n = len(df)
    train_end = int(n * TRAIN_FRACTION)
    val_end = train_end + int(n * VALIDATION_FRACTION)

    train_df = df.iloc[:train_end]
    val_df = df.iloc[train_end:val_end]
    test_df = df.iloc[val_end:]

    for name, split_df in (("train", train_df), ("validation", val_df), ("test", test_df)):
        if len(split_df) < MIN_ROWS_PER_SPLIT:
            raise InsufficientDataError(
                f"The {name} split has only {len(split_df)} row(s) after feature engineering; "
                f"at least {MIN_ROWS_PER_SPLIT} are required. Generate or import more history "
                "for this network before training."
            )

    boundaries = {
        "train_start": train_df.index[0].isoformat(),
        "train_end": train_df.index[-1].isoformat(),
        "validation_start": val_df.index[0].isoformat(),
        "validation_end": val_df.index[-1].isoformat(),
        "test_start": test_df.index[0].isoformat(),
        "test_end": test_df.index[-1].isoformat(),
        "train_rows": len(train_df),
        "validation_rows": len(val_df),
        "test_rows": len(test_df),
    }
    return train_df, val_df, test_df, boundaries
