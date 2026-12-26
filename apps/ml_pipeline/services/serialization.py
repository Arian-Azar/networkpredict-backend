"""
Joblib serialization for trained estimators (Section 9 of the Week 2
brief). Every artifact is written under settings.ML_ARTIFACTS_ROOT and
load_model() refuses to open anything outside it - in particular, this
module is never given a user-uploaded path. The only paths it ever loads
are ones it (or a previous run of this same service) wrote itself via
save_model(), recorded verbatim in ModelArtifact.file_path.
"""

from __future__ import annotations

from pathlib import Path

import joblib
from django.conf import settings


class UnsafeArtifactPathError(Exception):
    """Raised when a path falls outside the server-controlled artifacts root."""


def _artifacts_root() -> Path:
    root = Path(settings.ML_ARTIFACTS_ROOT)
    root.mkdir(parents=True, exist_ok=True)
    return root


def artifact_path_for(experiment_id: int, algorithm: str) -> Path:
    return _artifacts_root() / f"experiment_{experiment_id}" / f"{algorithm}.joblib"


def save_model(estimator, experiment_id: int, algorithm: str) -> str:
    path = artifact_path_for(experiment_id, algorithm)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(estimator, path)
    return str(path)


def load_model(file_path: str):
    """Loads a previously saved estimator. Refuses any path outside ML_ARTIFACTS_ROOT."""
    root = _artifacts_root().resolve()
    resolved = Path(file_path).resolve()
    if root not in resolved.parents and resolved != root:
        raise UnsafeArtifactPathError(f"Refusing to load a model artifact outside {root}: {resolved}")
    if not resolved.exists():
        raise FileNotFoundError(f"No artifact at {resolved}")
    return joblib.load(resolved)
