import tempfile
from pathlib import Path

from django.test import TestCase, override_settings
from sklearn.linear_model import LinearRegression

from apps.ml_pipeline.services.serialization import UnsafeArtifactPathError, load_model, save_model


class SerializationTests(TestCase):
    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            with override_settings(ML_ARTIFACTS_ROOT=tmp):
                model = LinearRegression().fit([[1], [2], [3]], [2, 4, 6])
                path = save_model(model, experiment_id=1, algorithm="linear_regression")
                loaded = load_model(path)
                self.assertAlmostEqual(loaded.predict([[4]])[0], 8.0, places=4)

    def test_refuses_to_load_outside_artifacts_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            with override_settings(ML_ARTIFACTS_ROOT=tmp):
                outside_path = Path(tempfile.gettempdir()) / "not_an_artifact.joblib"
                outside_path.write_text("not a real model")
                try:
                    with self.assertRaises(UnsafeArtifactPathError):
                        load_model(str(outside_path))
                finally:
                    outside_path.unlink(missing_ok=True)

    def test_missing_artifact_raises_file_not_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            with override_settings(ML_ARTIFACTS_ROOT=tmp):
                missing_path = Path(tmp) / "experiment_999" / "linear_regression.joblib"
                with self.assertRaises(FileNotFoundError):
                    load_model(str(missing_path))
