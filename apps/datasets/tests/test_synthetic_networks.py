"""Synthetic generation on EXISTING networks: DB relationships, not just status codes."""

from datetime import datetime, timezone
from unittest import mock

from apps.common.testing import ApiTestCase
from apps.datasets.models import Dataset, TrafficRecord
from apps.datasets.services.synthetic_loader import network_seed
from apps.networks.models import Network

URL = "/api/v1/datasets/generate-synthetic/"
END = datetime(2026, 3, 1, tzinfo=timezone.utc)


class GenerateOnExistingNetworksTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.lab = Network.objects.create(name="Network Lab 01")
        self.office = Network.objects.create(name="Office LAN")

    def payload(self, **overrides):
        body = {
            "name": "Lab - Synthetic Test",
            "network_ids": [self.lab.id],
            "duration_days": 30,
            "aggregation_interval_seconds": 300,
            "random_seed": 42,
            "include_traffic_spikes": True,
            "end": END.isoformat(),
        }
        body.update(overrides)
        return body

    def post(self, **overrides):
        return self.client.post(URL, self.payload(**overrides), format="json")

    def test_one_network_creates_8640_records_linked_to_it(self):
        networks_before = Network.objects.count()
        response = self.post()
        self.assertEqual(response.status_code, 201, response.data)
        dataset = Dataset.objects.get(pk=response.data["dataset_id"])
        records = TrafficRecord.objects.filter(dataset=dataset)
        self.assertEqual(records.count(), 8640)
        self.assertEqual(set(records.values_list("network_id", flat=True)), {self.lab.id})
        self.assertEqual(set(records.values_list("source_label", flat=True)), {"synthetic"})
        self.assertEqual(Network.objects.count(), networks_before)  # nothing auto-created
        self.assertEqual(dataset.row_count, 8640)
        self.assertEqual(dataset.status, Dataset.Status.IMPORTED)
        self.assertEqual(response.data["total_records_created"], 8640)
        self.assertEqual(
            response.data["networks"], [{"id": self.lab.id, "name": "Network Lab 01", "records_created": 8640}]
        )

    def test_multiple_networks(self):
        response = self.post(network_ids=[self.lab.id, self.office.id])
        self.assertEqual(response.status_code, 201, response.data)
        dataset = Dataset.objects.get(pk=response.data["dataset_id"])
        self.assertEqual(dataset.row_count, 17280)
        for network in (self.lab, self.office):
            self.assertEqual(dataset.traffic_records.filter(network=network).count(), 8640)
        self.assertEqual([item["records_created"] for item in response.data["networks"]], [8640, 8640])

    def test_experiment_can_use_generated_pair(self):
        dataset_id = self.post(duration_days=10).data["dataset_id"]
        response = self.client.post(
            "/api/v1/experiments/",
            {"dataset": dataset_id, "network": self.lab.id, "random_seed": 1},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)

    def test_invalid_network_id_rejected(self):
        response = self.post(network_ids=[999999])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "network_not_found")
        self.assertFalse(Dataset.objects.exists())

    def test_duplicate_ids_rejected(self):
        response = self.post(network_ids=[self.lab.id, self.lab.id])
        self.assertEqual(response.status_code, 400)
        self.assertIn("network_ids", response.data)

    def test_empty_or_missing_ids_rejected(self):
        self.assertEqual(self.post(network_ids=[]).status_code, 400)
        body = self.payload()
        del body["network_ids"]
        self.assertEqual(self.client.post(URL, body, format="json").status_code, 400)

    def test_old_network_count_is_refused_and_creates_nothing(self):
        before = Network.objects.count()
        body = self.payload()
        body["network_count"] = 3
        response = self.client.post(URL, body, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Network.objects.count(), before)

    def test_names_instead_of_ids_rejected(self):
        self.assertEqual(self.post(network_ids=["Network Lab 01"]).status_code, 400)

    def test_inactive_network_rejected(self):
        self.office.is_active = False
        self.office.save()
        response = self.post(network_ids=[self.lab.id, self.office.id])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "network_inactive")
        self.assertFalse(Dataset.objects.exists())

    def test_roles(self):
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.post().status_code, 403)
        for user in (self.admin, self.analyst):
            self.client.force_authenticate(user)
            self.assertEqual(self.post(name=f"by {user.username}").status_code, 201)

    def test_too_many_rows_leaves_no_dataset(self):
        with self.settings(MAX_SYNTHETIC_ROWS=100):
            response = self.post()
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Dataset.objects.exists())

    def test_seed_is_reproducible_and_networks_differ(self):
        def series(network, name):
            response = self.post(network_ids=[self.lab.id, self.office.id], name=name, duration_days=3)
            dataset = Dataset.objects.get(pk=response.data["dataset_id"])
            return list(
                dataset.traffic_records.filter(network=network).values_list("bytes_in", "bytes_out")
            )

        first = series(self.lab, "a")
        self.assertEqual(first, series(self.lab, "b"))
        self.assertNotEqual(first, series(self.office, "c"))

    def test_network_seed_is_stable_and_independent_of_order(self):
        self.assertEqual(network_seed(42, 13), network_seed(42, 13))
        self.assertNotEqual(network_seed(42, 13), network_seed(42, 14))
        self.assertNotEqual(network_seed(42, 13), network_seed(43, 13))
        # Pinned value: guards against the derivation silently changing.
        self.assertEqual(network_seed(42, 13), 0x15095A01426C48AA)

    def test_spikes_toggle(self):
        def peak_ratio(spikes):
            response = self.post(include_traffic_spikes=spikes, duration_days=30, name=f"s{spikes}")
            totals = [
                row.bytes_in + row.bytes_out
                for row in TrafficRecord.objects.filter(dataset_id=response.data["dataset_id"])
                if row.timestamp.weekday() < 5 and row.timestamp.hour in (3, 4)  # overnight floor
            ]
            return max(totals) / (sum(totals) / len(totals))

        self.assertGreater(peak_ratio(True), 1.5)  # spikes stand out of the floor
        self.assertLess(peak_ratio(False), 1.5)  # noise only

    def test_generation_failure_marks_dataset_failed_and_writes_nothing(self):
        with mock.patch(
            "apps.datasets.services.synthetic_loader.generate_synthetic_traffic",
            side_effect=RuntimeError("secret internals"),
        ):
            response = self.post()
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret", str(response.data))
        dataset = Dataset.objects.get()
        self.assertEqual(dataset.status, Dataset.Status.FAILED)
        self.assertTrue(dataset.error_summary)
        self.assertFalse(TrafficRecord.objects.exists())


class ExistingDatasetEndpointTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.network = Network.objects.create(name="Lab")
        self.dataset = Dataset.objects.create(
            name="d", source_type=Dataset.SourceType.SYNTHETIC, aggregation_interval_seconds=3600
        )

    def body(self, **overrides):
        body = {
            "network": self.network.id,
            "start": "2026-01-01T00:00:00Z",
            "end": "2026-01-03T00:00:00Z",
            "interval_seconds": 3600,
            "seed": 1,
        }
        body.update(overrides)
        return body

    def test_duplicate_generation_is_rejected_without_deleting(self):
        url = f"/api/v1/datasets/{self.dataset.id}/generate-synthetic/"
        self.assertEqual(self.client.post(url, self.body(), format="json").status_code, 200)
        response = self.client.post(url, self.body(), format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "dataset_network_data_exists")
        self.assertEqual(self.dataset.traffic_records.count(), 48)

    def test_interval_must_match_dataset(self):
        url = f"/api/v1/datasets/{self.dataset.id}/generate-synthetic/"
        response = self.client.post(url, self.body(interval_seconds=300), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "aggregation_interval_mismatch")
        self.assertFalse(self.dataset.traffic_records.exists())
