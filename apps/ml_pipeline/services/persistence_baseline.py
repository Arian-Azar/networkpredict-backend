from __future__ import annotations

import pandas as pd


def baseline_predictions(df: pd.DataFrame) -> pd.Series:
    """The current reading (bytes_total_current) is the baseline's forecast for t + horizon."""
    return df["bytes_total_current"]
