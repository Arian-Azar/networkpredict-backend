"""
Preprocessing applied after loading (apps.ml_pipeline.services.data_loader)
and before feature engineering. Operates on plain DataFrames; touches
nothing in the database.

Every row dropped here is counted, never silently discarded (Section 2 of
the Week 2 brief): the counts are returned so the experiment record can
carry them.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass
class PreprocessingStats:
    input_rows: int = 0
    negative_value_rows_dropped: int = 0
    output_rows: int = 0
    expected_interval_seconds: float | None = None
    irregular_gap_count: int = 0

    def as_dict(self) -> dict:
        return {
            "input_rows": self.input_rows,
            "negative_value_rows_dropped": self.negative_value_rows_dropped,
            "output_rows": self.output_rows,
            "expected_interval_seconds": self.expected_interval_seconds,
            "irregular_gap_count": self.irregular_gap_count,
        }


def preprocess(df: pd.DataFrame) -> tuple[pd.DataFrame, PreprocessingStats]:
    stats = PreprocessingStats(input_rows=len(df))
    if df.empty:
        stats.output_rows = 0
        return df, stats

    df = df.copy()

    # Data type conversion: byte counters are integers; packets/flows may be
    # absent (NaN) depending on the dataset (Section 10 of the proposal), so
    # they stay nullable floats rather than being forced to int.
    for column in ("bytes_in", "bytes_out", "bytes_total"):
        df[column] = pd.to_numeric(df[column], errors="coerce")
    for column in ("packets", "flows"):
        if column in df.columns:
            df[column] = pd.to_numeric(df[column], errors="coerce")

    # Invalid numerical values: byte counts cannot be negative. Rows with a
    # negative reading are dropped rather than clipped, since a negative
    # value indicates a corrupt record, not a legitimate near-zero reading.
    negative_mask = (df["bytes_in"] < 0) | (df["bytes_out"] < 0)
    stats.negative_value_rows_dropped = int(negative_mask.sum())
    if stats.negative_value_rows_dropped:
        df = df[~negative_mask]

    # Aggregation-interval regularity: report gaps rather than silently
    # resampling or interpolating. A gap becomes a run of NaNs once lag and
    # rolling features are computed (Section 3), and those NaN rows are
    # dropped explicitly at that stage - so a gap here does not get
    # invented data, it gets reported and then naturally excluded later.
    if len(df) >= 2:
        deltas = df.index.to_series().diff().dropna().dt.total_seconds()
        if not deltas.empty:
            expected = deltas.mode().iloc[0]
            stats.expected_interval_seconds = float(expected)
            stats.irregular_gap_count = int((deltas != expected).sum())

    stats.output_rows = len(df)
    return df, stats


MAX_GRID_POINTS = 2_000_000


def align_to_interval(df: pd.DataFrame, interval_seconds: int) -> tuple[pd.DataFrame, int]:
    """
    Reindex onto a regular time grid so that positional lags equal time lags.
    Missing intervals become NaN rows, which feature engineering then drops.
    Returns the frame and the number of off-grid rows that were discarded.
    """
    if df.empty:
        return df, 0
    step = pd.Timedelta(seconds=interval_seconds)
    if (df.index[-1] - df.index[0]) / step >= MAX_GRID_POINTS:
        raise ValueError("The time range is too large for the aggregation interval.")
    on_grid = (df.index - df.index[0]) % step == pd.Timedelta(0)
    aligned = df[on_grid]
    grid = pd.date_range(aligned.index[0], aligned.index[-1], freq=step, name=df.index.name)
    return aligned.reindex(grid), int((~on_grid).sum())
