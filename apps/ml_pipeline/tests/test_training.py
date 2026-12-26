import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from django.test import TestCase, override_settings

from apps.datasets.models import Dataset, TrafficRecord
from apps.datasets.services.synthetic_generator import generate_synthetic_traffic
from apps.networks.models import Network
from apps.ml_pipeline.models import MLExperiment, ModelArtifact, ModelEvaluation
from apps.ml_pipeline.services.inference import predict_next_interval
from apps.ml_pipeline.services.model_registry import ALGORITHMS
from apps.ml_pipeline.services.splitting import InsufficientDataError
from apps.ml_pipeline.services.training import TrainingFailed, run_experiment


def _populate_synthetic_traffic(dataset: Dataset, network: Network, days: int, seed: int = 7) -> None:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    end = start + timedelta(days=days)
    rows = generate_synthetic_traffic(start, end, interval_seconds=3600, seed=seed)
    records = [
        TrafficRecord(
            dataset=dataset,
            network=network,
            timestamp=row["timestamp"],
            bytes_in=row["bytes_in"],
            bytes_out=row["bytes_out"],
            packets=row["packets"],
            flows=row["flows"],
            source_label=TrafficRecord.SourceLabel.SYNTHETIC,
        )
        for row in rows
    ]
    TrafficRecord.objects.bulk_create(records)
    dataset.row_count = len(records)
    dataset.save(update_fields=["row_count"])


class TrainingPipelineTests(TestCase):
    def setUp(self):
        self._artifacts_dir = tempfile.TemporaryDirectory()
        self._override = override_settings(ML_ARTIFACTS_ROOT=self._artifacts_dir.name)
        self._override.enable()
        self.network = Network.objects.create(name="pipeline-test-network")
        self.dataset = Dataset.objects.create(
            name="pipeline-test-dataset",
            source_type=Dataset.SourceType.SYNTHETIC,
            aggregation_interval_seconds=3600,
        )

    def tearDown(self):
        self._override.disable()
        self._artifacts_dir.cleanup()

    def test_full_pipeline_produces_artifacts_and_evaluations(self):
        _populate_synthetic_traffic(self.dataset, self.network, days=30)
        experiment = MLExperiment.objects.create(dataset=self.dataset, network=self.network)

        run_experiment(experiment)
        experiment.refresh_from_db()

        self.assertEqual(experiment.status, MLExperiment.Status.COMPLETED)
        self.assertIsNotNone(experiment.completed_at)

        artifacts = list(experiment.artifacts.all())
        self.assertEqual({a.algorithm for a in artifacts}, set(ALGORITHMS))

        for artifact in artifacts:
            self.assertTrue(Path(artifact.file_path).exists())
            evaluations = {e.split: e for e in artifact.evaluations.all()}
            self.assertEqual(set(evaluations.keys()), {"validation", "test"})
            for evaluation in evaluations.values():
                self.assertGreaterEqual(evaluation.mae, 0.0)
                self.assertGreaterEqual(evaluation.rmse, 0.0)

        self.assertEqual(set(experiment.baseline_metrics.keys()), {"validation", "test"})
        for metrics in experiment.baseline_metrics.values():
            self.assertEqual(set(metrics.keys()), {"mae", "mse", "rmse", "r2"})

        self.assertIn("lag_intervals", experiment.feature_config)
        self.assertIn("training_duration_seconds", experiment.feature_config)
        self.assertGreater(experiment.feature_config["training_duration_seconds"], 0.0)
        self.assertIn("train_rows", experiment.split_boundaries)

    def test_insufficient_history_marks_experiment_failed(self):
        _populate_synthetic_traffic(self.dataset, self.network, days=1)  # only 24 hourly rows
        experiment = MLExperiment.objects.create(dataset=self.dataset, network=self.network)

        with self.assertRaises(TrainingFailed):
            run_experiment(experiment)

        experiment.refresh_from_db()
        self.assertEqual(experiment.status, MLExperiment.Status.FAILED)
        self.assertTrue(experiment.failure_reason)
        self.assertEqual(ModelArtifact.objects.filter(experiment=experiment).count(), 0)

    def test_rerunning_does_not_overwrite_previous_experiment(self):
        _populate_synthetic_traffic(self.dataset, self.network, days=30)
        first = MLExperiment.objects.create(dataset=self.dataset, network=self.network)
        run_experiment(first)
        first_artifact_ids = set(ModelArtifact.objects.filter(experiment=first).values_list("id", flat=True))

        second = MLExperiment.objects.create(dataset=self.dataset, network=self.network)
        run_experiment(second)

        self.assertEqual(MLExperiment.objects.count(), 2)
        self.assertEqual(
            set(ModelArtifact.objects.filter(experiment=first).values_list("id", flat=True)),
            first_artifact_ids,
        )
        self.assertEqual(ModelArtifact.objects.filter(experiment=second).count(), 3)
        self.assertEqual(ModelEvaluation.objects.filter(model_artifact__experiment=first).count(), 6)
        self.assertEqual(ModelEvaluation.objects.filter(model_artifact__experiment=second).count(), 6)

    def test_prediction_is_deterministic_for_a_fixed_artifact(self):
        _populate_synthetic_traffic(self.dataset, self.network, days=30)
        experiment = MLExperiment.objects.create(dataset=self.dataset, network=self.network)
        run_experiment(experiment)

        artifact = experiment.artifacts.get(algorithm="random_forest")
        feature_row = {
            "bytes_total_current": 1_000_000,
            "bytes_total_lag_1": 950_000,
            "bytes_total_lag_2": 900_000,
            "bytes_total_lag_3": 890_000,
            "bytes_total_lag_6": 850_000,
            "bytes_total_rolling_mean_3": 950_000,
            "bytes_total_rolling_mean_6": 920_000,
            "bytes_total_rolling_std_6": 50_000,
            "packets_lag_1": 1000,
            "flows_lag_1": 20,
            "hour_sin": 0.5,
            "hour_cos": 0.5,
            "dow_sin": 0.0,
            "dow_cos": 1.0,
            "is_weekend": 0,
        }
        first = predict_next_interval(artifact, feature_row)
        second = predict_next_interval(artifact, feature_row)
        self.assertEqual(first, second)
