from __future__ import annotations
import pandas as pd
from ..models import ModelArtifact
from .serialization import load_model


def predict_next_interval(model_artifact: ModelArtifact, feature_row: dict) -> float:

    estimator = load_model(model_artifact.file_path)
    X = pd.DataFrame([feature_row])
    prediction = estimator.predict(X)
    return float(prediction[0])
