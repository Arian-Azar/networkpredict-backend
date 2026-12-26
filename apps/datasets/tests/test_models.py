from datetime import datetime, timezone

from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.datasets.models import Dataset, TrafficRecord
from apps.networks.models import Network


class TrafficRecordConstraintTests(TestCase):
    def setUp(self):
        self.dataset = Dataset.objects.create(
            name="sample", source_type=Dataset.SourceType.CESNET, aggregation_interval_seconds=300
        )
        self.network_a = Network.objects.create(name="network-a")
        self.network_b = Network.objects.create(name="network-b")
        self.timestamp = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def test_same_timestamp_allowed_for_different_networks(self):
        """A dataset spanning multiple networks may have the same timestamp more than once."""
        TrafficRecord.objects.create(
            dataset=self.dataset,
            network=self.network_a,
            timestamp=self.timestamp,
            bytes_in=100,
            bytes_out=100,
            source_label=TrafficRecord.SourceLabel.CESNET,
        )
        # This must succeed: same dataset, same timestamp, different network.
        TrafficRecord.objects.create(
            dataset=self.dataset,
            network=self.network_b,
            timestamp=self.timestamp,
            bytes_in=200,
            bytes_out=200,
            source_label=TrafficRecord.SourceLabel.CESNET,
        )
        self.assertEqual(TrafficRecord.objects.count(), 2)

    def test_duplicate_dataset_network_timestamp_rejected(self):
        TrafficRecord.objects.create(
            dataset=self.dataset,
            network=self.network_a,
            timestamp=self.timestamp,
            bytes_in=100,
            bytes_out=100,
            source_label=TrafficRecord.SourceLabel.CESNET,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TrafficRecord.objects.create(
                    dataset=self.dataset,
                    network=self.network_a,
                    timestamp=self.timestamp,
                    bytes_in=999,
                    bytes_out=999,
                    source_label=TrafficRecord.SourceLabel.CESNET,
                )


class DatasetModelTests(TestCase):
    def test_dataset_has_no_direct_network_field(self):
        self.assertFalse(hasattr(Dataset, "network"))

    def test_aggregation_interval_is_required(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Dataset.objects.create(name="broken", source_type=Dataset.SourceType.SYNTHETIC, aggregation_interval_seconds=None)
