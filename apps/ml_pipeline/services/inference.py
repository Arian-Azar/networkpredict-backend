"""
Inference on top of a saved ModelArtifact (Section 10 of the Week 2
brief). Deliberately narrow: it loads a trained estimator and predicts
from a single feature row. Wiring this into the `Prediction` model and a
`/predictions/` endpoint is Week 3 scope (Section 13 of the roadmap);
this module only needs to exist and work on its own for Week 2.
"""

from __future__ import annotations

import pandas as pd

from ..models import ModelArtifact
from .serialization import load_model


def predict_next_interval(model_artifact: ModelArtifact, feature_row: dict) -> float:
    """
    `feature_row` must contain exactly the feature columns the artifact's
    experiment was trained with (see MLExperiment.feature_config). Returns
    the predicted bytes_total for one interval ahead of the row's origin.
    """
    estimator = load_model(model_artifact.file_path)
    X = pd.DataFrame([feature_row])
    prediction = estimator.predict(X)
    return float(prediction[0])
