"""
Persistence Baseline (Section 6 of the Week 2 brief, Section 8 of the
proposal): predicts that traffic at t + horizon equals the most recently
observed value at t. It has no parameters to fit and no artifact to save,
which is why it is stored as MLExperiment.baseline_metrics rather than as a
ModelArtifact/ModelEvaluation row - it is a reference, not a fourth
competing model.
"""

from __future__ import annotations

import pandas as pd


def baseline_predictions(df: pd.DataFrame) -> pd.Series:
    """The current reading (bytes_total_current) is the baseline's forecast for t + horizon."""
    return df["bytes_total_current"]
