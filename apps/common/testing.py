import tempfile
from datetime import datetime, timedelta, timezone
#This
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.datasets.models import Dataset
from apps.datasets.services.synthetic_loader import load_synthetic
from apps.networks.models import Network

User = get_user_model()
START = datetime(2026, 1, 1, tzinfo=timezone.utc)
PASSWORD = "Str0ng-pass-2026"


class ApiTestCase(APITestCase):
    def setUp(self):
        cache.clear()
        media = tempfile.TemporaryDirectory()
        artifacts = tempfile.TemporaryDirectory()
        sources = tempfile.TemporaryDirectory()
        for directory in (media, artifacts, sources):
            self.addCleanup(directory.cleanup)
        self.sources_root = sources.name
        override = override_settings(
            MEDIA_ROOT=media.name, ML_ARTIFACTS_ROOT=artifacts.name, CESNET_SOURCE_ROOT=sources.name
        )
        override.enable()
        self.addCleanup(override.disable)
        self.admin = self.make_user("admin-user", "admin")
        self.analyst = self.make_user("analyst-user", "analyst")
        self.viewer = self.make_user("viewer-user", "viewer")
        self.client.force_authenticate(self.analyst)

    def make_user(self, username, role):
        return User.objects.create_user(
            username=username, email=f"{username}@example.com", password=PASSWORD, role=role
        )

    def make_history(self, days=10, capacity=None, name="edge"):
        network = Network.objects.create(name=name, capacity_threshold_mbps=capacity)
        dataset = Dataset.objects.create(
            name=f"{name}-data", source_type=Dataset.SourceType.SYNTHETIC, aggregation_interval_seconds=3600
        )
        load_synthetic(dataset, [network], START, START + timedelta(days=days), 3600, seed=7)
        return network, dataset
