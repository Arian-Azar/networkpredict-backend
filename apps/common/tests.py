from datetime import timedelta
#This
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone
from rest_framework.authtoken.models import Token

from apps.common.testing import PASSWORD, ApiTestCase
from apps.datasets.models import Dataset, TrafficRecord
from apps.networks.models import Network

CSV = b"timestamp,network,bytes_in,bytes_out\n2026-01-01T00:00:00Z,a,10,20\n2026-01-01T01:00:00Z,a,30,40\nbad,a,1,1\n"


class AuthTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(None)

    def login(self, username="viewer-user"):
        return self.client.post("/api/v1/auth/login/", {"username": username, "password": PASSWORD})

    def test_token_authenticates_and_logout_revokes_it(self):
        token = self.login().data["token"]
        self.client.logout()
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(self.client.get("/api/v1/auth/me/").data["username"], "viewer-user")
        self.assertEqual(self.client.post("/api/v1/auth/logout/").status_code, 204)
        self.assertIn(self.client.get("/api/v1/auth/me/").status_code, (401, 403))

    def test_expired_token_is_rejected_and_login_issues_a_new_one(self):
        first = self.login().data["token"]
        Token.objects.update(created=timezone.now() - timedelta(days=30))
        self.client.logout()
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {first}")
        self.assertIn(self.client.get("/api/v1/auth/me/").status_code, (401, 403))
        self.client.credentials()
        self.assertNotEqual(self.login().data["token"], first)

    def test_weak_password_is_rejected(self):
        response = self.client.post(
            "/api/v1/auth/register/", {"username": "new", "email": "n@example.com", "password": "12345678"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data)

    def test_login_is_throttled(self):
        codes = [self.client.post("/api/v1/auth/login/", {}).status_code for _ in range(25)]
        self.assertIn(429, codes)


class NetworkApiTests(ApiTestCase):
    def test_list_is_paginated(self):
        Network.objects.bulk_create(Network(name=f"n{index:03}") for index in range(30))
        data = self.client.get("/api/v1/networks/").data
        self.assertEqual((data["count"], len(data["results"])), (30, 25))

    def test_only_admin_deletes_and_history_blocks_deletion(self):
        network, _ = self.make_history(days=2)
        url = f"/api/v1/networks/{network.id}/"
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.delete(url).status_code, 409)

    def test_traffic_window_and_validation(self):
        network, _ = self.make_history(days=3)
        url = f"/api/v1/networks/{network.id}/traffic/"
        self.assertEqual(self.client.get(url, {"window": "24h", "dataset": "latest"}).data["count"], 24)
        self.assertEqual(self.client.get(url, {"window": "1y"}).status_code, 400)
        self.assertEqual(self.client.get(url, {"start": "yesterday"}).status_code, 400)
        self.assertEqual(self.client.get("/api/v1/networks/999999/traffic/").status_code, 404)


class IngestionTests(ApiTestCase):
    def upload(self, content=CSV):
        return self.client.post(
            "/api/v1/datasets/upload/",
            {"name": "u", "aggregation_interval_seconds": 3600, "file": SimpleUploadedFile("u.csv", content, content_type="text/csv")},
            format="multipart",
        )

    def test_upload_is_imported_by_worker(self):
        response = self.upload()
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["import_queued"])
        self.assertNotIn("file_reference", response.data)
        call_command("run_ml_worker", "--once", verbosity=0, stdout=open("/dev/null", "w"))
        dataset = Dataset.objects.get(pk=response.data["id"])
        self.assertEqual((dataset.status, dataset.row_count), ("imported", 2))
        self.assertEqual(dataset.import_summary["rows_rejected"], 1)

    def test_upload_with_missing_columns_is_rejected(self):
        response = self.upload(b"a,b\n1,2\n")
        self.assertEqual(response.status_code, 400)
        self.assertIn("file", response.data)
        self.assertFalse(Dataset.objects.exists())

    def test_viewer_cannot_upload(self):
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.upload().status_code, 403)

    def test_generate_synthetic(self):
        networks = [Network.objects.create(name=f"n{i}") for i in range(2)]
        response = self.client.post(
            "/api/v1/datasets/generate-synthetic/",
            {
                "name": "s",
                "network_ids": [network.id for network in networks],
                "duration_days": 2,
                "aggregation_interval_seconds": 3600,
                "random_seed": 1,
            },
            format="json",
        )
        self.assertEqual((response.status_code, response.data["total_records"]), (201, 96))

    def test_cesnet_path_cannot_escape_source_root(self):
        dataset = Dataset.objects.create(name="c", source_type="cesnet", aggregation_interval_seconds=3600)
        for path in ("../../etc/passwd", "/etc/hosts", "missing.csv"):
            response = self.client.post(f"/api/v1/datasets/{dataset.id}/import-cesnet/", {"file_path": path})
            self.assertEqual(response.status_code, 400, path)

    def test_native_cesnet_layout_is_imported(self):
        with open(f"{self.sources_root}/101.csv", "w") as handle:
            handle.write("id_time,n_flows,n_packets,n_bytes,dir_ratio_bytes\n0,5,50,1000,0.25\n1,6,60,2000,1\n")
        with open(f"{self.sources_root}/times_1_hour.csv", "w") as handle:
            handle.write("id_time,time\n0,2023-10-09 00:00:00+00:00\n1,2023-10-09 01:00:00+00:00\n")
        self.assertEqual(self.client.get("/api/v1/datasets/cesnet-sources/").data, ["101.csv"])
        dataset = Dataset.objects.create(name="c", source_type="cesnet", aggregation_interval_seconds=3600)
        response = self.client.post(f"/api/v1/datasets/{dataset.id}/import-cesnet/", {"file_path": "101.csv"})
        self.assertEqual(response.status_code, 202)
        call_command("run_ml_worker", "--once", stdout=open("/dev/null", "w"))
        dataset.refresh_from_db()
        self.assertEqual(dataset.status, "imported", dataset.error_summary)
        first = TrafficRecord.objects.filter(dataset=dataset).order_by("timestamp").first()
        self.assertEqual((first.bytes_out, first.bytes_in, first.network.name), (250, 750, "cesnet-101"))

    def test_cesnet_attach_then_import(self):
        dataset = Dataset.objects.create(name="c", source_type="cesnet", aggregation_interval_seconds=3600)
        content = b"time,id_time,n_bytes,dir_ratio_bytes\n2026-01-01T00:00:00Z,0,100,0.5\n"
        attached = self.client.post(
            f"/api/v1/datasets/{dataset.id}/upload/",
            {"file": SimpleUploadedFile("77.csv", content, content_type="text/csv")},
            format="multipart",
        )
        self.assertEqual((attached.status_code, attached.data["has_file"]), (200, True), attached.data)
        self.assertEqual(self.client.post(f"/api/v1/datasets/{dataset.id}/import-cesnet/").status_code, 202)
        call_command("run_ml_worker", "--once", stdout=open("/dev/null", "w"))
        dataset.refresh_from_db()
        self.assertEqual((dataset.status, dataset.row_count), ("imported", 1), dataset.error_summary)
