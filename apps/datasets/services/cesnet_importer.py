"""
CESNET-TimeSeries24 importer.

Two layouts are accepted. The published per-entity series carry `id_time`,
`n_bytes` and `dir_ratio_bytes` (1 means all outgoing, 0 all incoming), with
absolute time in a separate `times_*.csv` table and the entity identified by
the file name. A combined table described by a configurable ColumnMapping is
also supported. Verify the layout against the downloaded release before use.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from django.db import transaction
from django.utils import timezone

from apps.networks.models import Network

from ..models import Dataset, TrafficRecord


@dataclass(frozen=True)
class ColumnMapping:
    """
    Maps CESNET CSV column names to internal fields. `timestamp_column`,
    `entity_column`, and at least one of `bytes_in_column`/`bytes_out_column`
    are required; `packets_column`/`flows_column` are optional because they
    are not guaranteed to exist at every aggregation level.
    """

    timestamp_column: str = "time"
    entity_column: str = "id"
    bytes_in_column: str | None = "n_bytes_in"
    bytes_out_column: str | None = "n_bytes_out"
    packets_column: str | None = "n_packets"
    flows_column: str | None = "n_flows"

    def required_columns(self) -> list[str]:
        required = [self.timestamp_column, self.entity_column]
        if not self.bytes_in_column and not self.bytes_out_column:
            raise ValueError("At least one of bytes_in_column/bytes_out_column must be set")
        required += [c for c in (self.bytes_in_column, self.bytes_out_column) if c]
        return required

    def optional_columns(self) -> dict[str, str | None]:
        return {"packets": self.packets_column, "flows": self.flows_column}


DEFAULT_COLUMN_MAPPING = ColumnMapping()


@dataclass
class ImportStats:
    rows_processed: int = 0
    rows_accepted: int = 0
    rows_rejected: int = 0
    networks_discovered: int = 0
    missing_optional_columns: list[str] = field(default_factory=list)
    missing_required_columns: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "rows_processed": self.rows_processed,
            "rows_accepted": self.rows_accepted,
            "rows_rejected": self.rows_rejected,
            "networks_discovered": self.networks_discovered,
            "missing_optional_columns": self.missing_optional_columns,
            "missing_required_columns": self.missing_required_columns,
        }


def validate_schema(columns: list[str], mapping: ColumnMapping = DEFAULT_COLUMN_MAPPING) -> ImportStats:
    """Checks which required/optional columns are present, without reading any rows."""
    stats = ImportStats()
    stats.missing_required_columns = [c for c in mapping.required_columns() if c not in columns]
    stats.missing_optional_columns = [
        internal_name
        for internal_name, source_column in mapping.optional_columns().items()
        if source_column and source_column not in columns
    ]
    return stats


def is_native_layout(columns) -> bool:
    return {"n_bytes", "dir_ratio_bytes"} <= set(columns)


def normalize_native(frame: pd.DataFrame, times_path, entity: str) -> pd.DataFrame:
    if "time" not in frame.columns:
        if "id_time" not in frame.columns or times_path is None:
            raise ValueError("A CESNET times table is required to resolve id_time.")
        times = pd.read_csv(times_path)
        if not {"id_time", "time"} <= set(times.columns):
            raise ValueError("The times table must contain id_time and time columns.")
        frame = frame.merge(times[["id_time", "time"]], on="id_time", how="left")
    total = pd.to_numeric(frame["n_bytes"], errors="coerce")
    ratio = pd.to_numeric(frame["dir_ratio_bytes"], errors="coerce").clip(0, 1)
    outgoing = (total * ratio).round()
    normalized = pd.DataFrame(
        {"time": frame["time"], "id": entity, "n_bytes_in": total - outgoing, "n_bytes_out": outgoing}
    )
    for column in ("n_packets", "n_flows"):
        if column in frame.columns:
            normalized[column] = frame[column]
    return normalized


def import_cesnet_csv(
    file_path: str,
    dataset: Dataset,
    mapping: ColumnMapping = DEFAULT_COLUMN_MAPPING,
    times_path=None,
    entity: str | None = None,
) -> ImportStats:
    """
    Import a CESNET-format CSV into TrafficRecord rows for the given
    Dataset. Creates or reuses one Network per distinct entity value found
    in the file. Duplicate (dataset, network, timestamp) rows are skipped
    rather than erroring, so re-running an import is safe.
    """
    dataframe = pd.read_csv(file_path)
    if is_native_layout(dataframe.columns):
        dataframe = normalize_native(dataframe, times_path, entity or Path(file_path).stem)
        mapping = DEFAULT_COLUMN_MAPPING

    schema_stats = validate_schema(list(dataframe.columns), mapping)
    if schema_stats.missing_required_columns:
        dataset.status = Dataset.Status.FAILED
        dataset.save(update_fields=["status"])
        return schema_stats

    stats = ImportStats(missing_optional_columns=schema_stats.missing_optional_columns)
    stats.rows_processed = len(dataframe)

    network_cache: dict[str, Network] = {}
    records_to_create: list[TrafficRecord] = []

    for row in dataframe.itertuples(index=False):
        row_dict = row._asdict()
        entity_value = str(row_dict.get(mapping.entity_column, "")).strip()
        timestamp_value = row_dict.get(mapping.timestamp_column)

        if not entity_value or pd.isna(timestamp_value):
            stats.rows_rejected += 1
            continue

        timestamp = pd.to_datetime(timestamp_value, utc=True, errors="coerce")
        if pd.isna(timestamp):
            stats.rows_rejected += 1
            continue

        if entity_value not in network_cache:
            network, _ = Network.objects.get_or_create(
                name=f"cesnet-{entity_value}",
                defaults={"description": f"CESNET entity '{entity_value}' (auto-registered on import)"},
            )
            network_cache[entity_value] = network

        bytes_in = _safe_int(row_dict.get(mapping.bytes_in_column)) if mapping.bytes_in_column else 0
        bytes_out = _safe_int(row_dict.get(mapping.bytes_out_column)) if mapping.bytes_out_column else 0
        if bytes_in is None and bytes_out is None:
            stats.rows_rejected += 1
            continue

        packets = _safe_int(row_dict.get(mapping.packets_column)) if mapping.packets_column else None
        flows = _safe_int(row_dict.get(mapping.flows_column)) if mapping.flows_column else None

        records_to_create.append(
            TrafficRecord(
                dataset=dataset,
                network=network_cache[entity_value],
                timestamp=timestamp,
                bytes_in=bytes_in or 0,
                bytes_out=bytes_out or 0,
                packets=packets,
                flows=flows,
                source_label=TrafficRecord.SourceLabel.CESNET,
            )
        )

    stats.networks_discovered = len(network_cache)

    with transaction.atomic():
        # bulk_create(..., ignore_conflicts=True) returns the objects passed
        # in, not just the ones actually inserted, so a before/after count is
        # used to find how many duplicates (by the unique constraint) were
        # skipped rather than trusting the returned list's length.
        count_before = TrafficRecord.objects.filter(dataset=dataset).count()
        TrafficRecord.objects.bulk_create(records_to_create, ignore_conflicts=True)
        count_after = TrafficRecord.objects.filter(dataset=dataset).count()
        stats.rows_accepted = count_after - count_before
        dataset.row_count = (dataset.row_count or 0) + stats.rows_accepted
        dataset.status = Dataset.Status.IMPORTED
        dataset.imported_at = timezone.now()
        dataset.save(update_fields=["row_count", "status", "imported_at"])

    return stats


def _safe_int(value) -> int | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
