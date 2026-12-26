import math
import tempfile
from datetime import datetime, timedelta, timezone

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.datasets.models import Dataset, TrafficRecord
from apps.ml_pipeline.models import MLExperiment
from apps.ml_pipeline.services.training import run_experiment
from apps.networks.models import Network


@override_settings(ML_ARTIFACTS_ROOT=tempfile.mkdtemp())
class HorizonTests(TestCase):
    def test_walk_forward_and_forecast_path(self):
        user = get_user_model().objects.create_superuser(username="h", email="h@x.io", password="pass-12345-x")
        network = Network.objects.create(name="n", capacity_threshold_mbps=10)
        dataset = Dataset.objects.create(
            name="d", source_type="synthetic", aggregation_interval_seconds=3600, status="imported"
        )
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        TrafficRecord.objects.bulk_create(
            TrafficRecord(
                dataset=dataset,
                network=network,
                timestamp=start + timedelta(hours=i),
                bytes_in=int(1e6 * (2 + math.sin(i / 4))),
                bytes_out=1000,
            )
            for i in range(300)
        )
        experiment = MLExperiment.objects.create(
            dataset=dataset, network=network, horizons=[1, 3], walk_forward_folds=3
        )
        run_experiment(experiment)
        client = APIClient()
        client.force_authenticate(user)
        walk = client.get(f"/api/v1/experiments/{experiment.id}/walk-forward/").json()
        self.assertEqual(len(walk["results"]), 6)
        response = client.post(
            "/api/v1/predictions/forecast-path/",
            {"experiment": experiment.id, "network": network.id, "algorithm": "linear_regression"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual([p["horizon_minutes"] for p in response.json()["path"]], [60, 180])
        best = client.post(
            "/api/v1/predictions/forecast-path/",
            {"experiment": experiment.id, "network": network.id, "algorithm": "best"},
            format="json",
        )
        self.assertEqual(best.status_code, 200, best.content)
        self.assertEqual(len(best.json()["path"]), 2)
