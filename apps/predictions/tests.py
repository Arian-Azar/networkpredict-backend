from datetime import timedelta

from django.core.management import call_command

from apps.alerts.models import Alert
from apps.common.testing import START, ApiTestCase
from apps.datasets.models import TrafficRecord
from apps.ml_pipeline.models import MLExperiment
from apps.ml_pipeline.services.preprocessing import align_to_interval, preprocess
from apps.ml_pipeline.services.queue import claim_next_experiment, recover_stale_experiments
from apps.ml_pipeline.services.data_loader import load_traffic_dataframe
from apps.predictions.models import Prediction


class ForecastFlowTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.network, self.dataset = self.make_history(days=10, capacity="0.05")

    def train(self):
        response = self.client.post(
            "/api/v1/experiments/", {"dataset": self.dataset.id, "network": self.network.id}, format="json"
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["status"], "queued")
        call_command("run_ml_worker", "--once", stdout=open("/dev/null", "w"))
        experiment = MLExperiment.objects.get(pk=response.data["id"])
        self.assertEqual(experiment.status, "completed", experiment.failure_reason)
        return experiment

    def forecast(self, artifact, **extra):
        return self.client.post(
            "/api/v1/predictions/forecast/",
            {"model_artifact": artifact.id, "network": self.network.id, "horizon_minutes": 60, **extra},
            format="json",
        )

    def test_forecast_alert_dashboard_and_backfill(self):
        experiment = self.train()
        results = self.client.get(f"/api/v1/experiments/{experiment.id}/results/").data
        self.assertEqual(len(results["models"]), 3)
        self.assertNotIn("file_path", results["models"][0])
        artifact = experiment.artifacts.get(algorithm="linear_regression")

        created = self.forecast(artifact)
        self.assertEqual(created.status_code, 201, created.data)
        self.assertIsNone(created.data["actual_mbps"])
        self.assertEqual(self.forecast(artifact).status_code, 200)
        self.assertEqual(Prediction.objects.count(), 1)

        past = self.forecast(artifact, forecast_origin=(START + timedelta(days=5)).isoformat())
        self.assertEqual(past.status_code, 201, past.data)
        self.assertIsNotNone(past.data["actual_mbps"])
        self.assertEqual(self.client.get("/api/v1/predictions/compare/").data["results"][0]["count"], 1)

        alert = Alert.objects.first()
        self.assertIsNotNone(alert)
        for path in ("summary", "traffic", "forecast", "model-comparison", "recent-alerts"):
            response = self.client.get(f"/api/v1/dashboard/{path}/", {"network": self.network.id})
            self.assertEqual(response.status_code, 200, path)
        summary = self.client.get("/api/v1/dashboard/summary/").data
        self.assertEqual(summary["latest_completed_experiment"]["id"], experiment.id)
        self.assertIsNotNone(summary["latest_forecast_mbps"])

        url = f"/api/v1/alerts/{alert.id}/"
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.post(url + "acknowledge/").status_code, 403)
        self.client.force_authenticate(self.analyst)
        self.assertEqual(self.client.post(url + "acknowledge/").data["status"], "acknowledged")
        self.assertEqual(self.client.post(url + "acknowledge/").status_code, 409)
        self.assertEqual(self.client.post(url + "resolve/").data["status"], "resolved")
        self.assertEqual(self.client.post(url + "resolve/").status_code, 409)

    def test_forecast_rejects_wrong_horizon_and_gap(self):
        artifact = self.train().artifacts.first()
        wrong = self.client.post(
            "/api/v1/predictions/forecast/",
            {"model_artifact": artifact.id, "network": self.network.id, "horizon_minutes": 5},
            format="json",
        )
        self.assertIn("horizon_minutes", wrong.data)
        origin = START + timedelta(days=5)
        TrafficRecord.objects.filter(timestamp=origin - timedelta(hours=2)).delete()
        gap = self.forecast(artifact, forecast_origin=origin.isoformat())
        self.assertEqual(gap.status_code, 400)

    def test_experiment_validation(self):
        other, _ = self.make_history(days=2, name="short")
        for body in (
            {"dataset": self.dataset.id, "network": other.id},
            {
                "dataset": self.dataset.id,
                "network": self.network.id,
                "feature_config": {"hyperparameters": {"random_forest": {"n_estimators": 10**6}}},
            },
        ):
            self.assertEqual(self.client.post("/api/v1/experiments/", body, format="json").status_code, 400)

    def test_queue_claims_once_and_recovers_stale(self):
        experiment = MLExperiment.objects.create(dataset=self.dataset, network=self.network)
        self.assertEqual(claim_next_experiment().pk, experiment.pk)
        self.assertIsNone(claim_next_experiment())
        self.assertEqual(recover_stale_experiments(timedelta(0)), 1)
        self.assertIsNotNone(claim_next_experiment())

    def test_alignment_exposes_gaps(self):
        TrafficRecord.objects.filter(timestamp=START + timedelta(hours=5)).delete()
        frame, _ = preprocess(load_traffic_dataframe(self.dataset, self.network)[0])
        aligned, off_grid = align_to_interval(frame, 3600)
        self.assertEqual((len(aligned), off_grid), (240, 0))
        self.assertTrue(aligned.iloc[5].isna().all())
