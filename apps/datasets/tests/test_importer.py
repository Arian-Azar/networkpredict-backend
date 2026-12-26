import csv
import tempfile
from pathlib import Path

from django.test import TestCase

from apps.datasets.models import Dataset, TrafficRecord
from apps.datasets.services.cesnet_importer import ColumnMapping, import_cesnet_csv, validate_schema
from apps.networks.models import Network


def _write_csv(rows: list[dict], fieldnames: list[str]) -> str:
    tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, newline="")
    writer = csv.DictWriter(tmp, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    tmp.close()
    return tmp.name


class SchemaValidationTests(TestCase):
    def test_detects_missing_required_column(self):
        stats = validate_schema(["id", "n_bytes_in", "n_bytes_out"])  # no "time"
        self.assertIn("time", stats.missing_required_columns)

    def test_detects_missing_optional_columns(self):
        stats = validate_schema(["time", "id", "n_bytes_in", "n_bytes_out"])  # no packets/flows
        self.assertIn("packets", stats.missing_optional_columns)
        self.assertIn("flows", stats.missing_optional_columns)

    def test_complete_schema_has_no_gaps(self):
        columns = ["time", "id", "n_bytes_in", "n_bytes_out", "n_packets", "n_flows"]
        stats = validate_schema(columns)
        self.assertEqual(stats.missing_required_columns, [])
        self.assertEqual(stats.missing_optional_columns, [])


class ImportCesnetCsvTests(TestCase):
    def setUp(self):
        self.dataset = Dataset.objects.create(
            name="cesnet-sample", source_type=Dataset.SourceType.CESNET, aggregation_interval_seconds=300
        )
        self.fieldnames = ["time", "id", "n_bytes_in", "n_bytes_out", "n_packets"]
        self.rows = [
            {"time": "2026-01-01T00:00:00Z", "id": "inst-1", "n_bytes_in": "1000", "n_bytes_out": "2000", "n_packets": "10"},
            {"time": "2026-01-01T00:05:00Z", "id": "inst-1", "n_bytes_in": "1100", "n_bytes_out": "2100", "n_packets": "11"},
            {"time": "2026-01-01T00:00:00Z", "id": "inst-2", "n_bytes_in": "500", "n_bytes_out": "600", "n_packets": "5"},
        ]
        self.csv_path = _write_csv(self.rows, self.fieldnames)

    def tearDown(self):
        Path(self.csv_path).unlink(missing_ok=True)

    def test_creates_one_network_per_distinct_entity(self):
        import_cesnet_csv(self.csv_path, self.dataset)
        self.assertTrue(Network.objects.filter(name="cesnet-inst-1").exists())
        self.assertTrue(Network.objects.filter(name="cesnet-inst-2").exists())
        self.assertEqual(Network.objects.count(), 2)

    def test_all_valid_rows_are_accepted(self):
        stats = import_cesnet_csv(self.csv_path, self.dataset)
        self.assertEqual(stats.rows_accepted, 3)
        self.assertEqual(TrafficRecord.objects.count(), 3)

    def test_rows_missing_a_packets_column_still_import_without_inventing_values(self):
        no_packets_rows = [{k: v for k, v in row.items() if k != "n_packets"} for row in self.rows]
        csv_path = _write_csv(no_packets_rows, ["time", "id", "n_bytes_in", "n_bytes_out"])
        try:
            stats = import_cesnet_csv(csv_path, self.dataset)
            self.assertIn("packets", stats.missing_optional_columns)
            record = TrafficRecord.objects.first()
            self.assertIsNone(record.packets)
        finally:
            Path(csv_path).unlink(missing_ok=True)

    def test_rerunning_import_does_not_duplicate_rows(self):
        import_cesnet_csv(self.csv_path, self.dataset)
        second_stats = import_cesnet_csv(self.csv_path, self.dataset)
        self.assertEqual(second_stats.rows_accepted, 0)
        self.assertEqual(TrafficRecord.objects.count(), 3)

    def test_missing_required_column_fails_without_importing_rows(self):
        bad_csv = _write_csv(
            [{"id": "inst-1", "n_bytes_in": "1", "n_bytes_out": "1"}],
            ["id", "n_bytes_in", "n_bytes_out"],
        )
        try:
            stats = import_cesnet_csv(bad_csv, self.dataset)
            self.assertIn("time", stats.missing_required_columns)
            self.assertEqual(TrafficRecord.objects.count(), 0)
        finally:
            Path(bad_csv).unlink(missing_ok=True)

    def test_custom_column_mapping_is_respected(self):
        rows = [{"ts": "2026-01-01T00:00:00Z", "entity": "x", "bin": "1", "bout": "2"}]
        csv_path = _write_csv(rows, ["ts", "entity", "bin", "bout"])
        mapping = ColumnMapping(
            timestamp_column="ts",
            entity_column="entity",
            bytes_in_column="bin",
            bytes_out_column="bout",
            packets_column=None,
            flows_column=None,
        )
        try:
            stats = import_cesnet_csv(csv_path, self.dataset, mapping=mapping)
            self.assertEqual(stats.rows_accepted, 1)
            self.assertTrue(Network.objects.filter(name="cesnet-x").exists())
        finally:
            Path(csv_path).unlink(missing_ok=True)
