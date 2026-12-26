"""
Loads one (Dataset, Network) pair's TrafficRecord rows into a pandas
DataFrame and validates basic time-series integrity before anything else
touches the data.

This is the one place that knows about TrafficRecord/the ORM; everything
downstream in the ML pipeline works on plain DataFrames, so synthetic and
CESNET data go through the same interface despite having different
optional columns available (Section 1 of the Week 2 brief).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from apps.datasets.models import Dataset, TrafficRecord
from apps.networks.models import Network


@dataclass
class LoadStats:
    row_count: int = 0
    duplicate_timestamps_dropped: int = 0
    non_chronological_input: bool = False
    missing_bytes_rows_dropped: int = 0
    packets_available: bool = False
    flows_available: bool = False
    issues: list[str] = field(default_factory=list)


def load_traffic_dataframe(dataset: Dataset, network: Network) -> tuple[pd.DataFrame, LoadStats]:
    """
    Returns (dataframe, stats). The dataframe is indexed by timestamp,
    strictly increasing and unique, with columns:
        bytes_in, bytes_out, bytes_total, packets, flows
    `packets`/`flows` may be entirely NaN if the dataset never populated
    them (Section 10 of the proposal) - this is reported, not hidden.
    """
    queryset = TrafficRecord.objects.filter(dataset=dataset, network=network).order_by("timestamp")
    records = list(
        queryset.values("timestamp", "bytes_in", "bytes_out", "packets", "flows")
    )

    stats = LoadStats(row_count=len(records))
    if not records:
        return pd.DataFrame(columns=["bytes_in", "bytes_out", "bytes_total", "packets", "flows"]), stats

    df = pd.DataFrame.from_records(records)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)

    # TrafficRecord.timestamp has no DB ordering guarantee beyond the query,
    # so re-check rather than assume the ORM's `order_by` was honored by the
    # caller downstream.
    if not df["timestamp"].is_monotonic_increasing:
        stats.non_chronological_input = True
        df = df.sort_values("timestamp")

    duplicate_mask = df["timestamp"].duplicated(keep="first")
    stats.duplicate_timestamps_dropped = int(duplicate_mask.sum())
    if stats.duplicate_timestamps_dropped:
        stats.issues.append(
            f"{stats.duplicate_timestamps_dropped} duplicate timestamp(s) dropped "
            "(the unique constraint on TrafficRecord should normally prevent this)."
        )
        df = df[~duplicate_mask]

    df = df.set_index("timestamp")

    missing_bytes_mask = df["bytes_in"].isna() | df["bytes_out"].isna()
    stats.missing_bytes_rows_dropped = int(missing_bytes_mask.sum())
    if stats.missing_bytes_rows_dropped:
        stats.issues.append(f"{stats.missing_bytes_rows_dropped} row(s) missing bytes_in/bytes_out dropped.")
        df = df[~missing_bytes_mask]

    df["bytes_total"] = df["bytes_in"] + df["bytes_out"]

    stats.packets_available = df["packets"].notna().any()
    stats.flows_available = df["flows"].notna().any()
    if not stats.packets_available:
        stats.issues.append("packets column has no data for this network/dataset; packets_lag_1 will be omitted.")
    if not stats.flows_available:
        stats.issues.append("flows column has no data for this network/dataset; flows_lag_1 will be omitted.")

    return df, stats
