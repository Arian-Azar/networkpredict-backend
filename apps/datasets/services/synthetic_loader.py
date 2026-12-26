import hashlib
import math
from datetime import datetime

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ..models import Dataset, TrafficRecord
from .synthetic_generator import GeneratorConfig, generate_synthetic_traffic


class TooManyRows(ValueError):
    pass


class IntervalMismatch(ValueError):
    """The requested interval differs from the dataset's configured interval."""


class DuplicateGeneration(ValueError):
    """The dataset already holds records for one or more of the selected networks."""

    def __init__(self, network_ids: list[int]):
        self.network_ids = network_ids
        super().__init__(f"Dataset already contains records for networks: {network_ids}")


def network_seed(seed: int, network_id: int) -> int:
    """
    Derive a stable per-network seed from the user's seed and the network id.

    Python's built-in hash() is salted per process, so it cannot be used for
    reproducible data. SHA-256 of "seed:network_id" is stable everywhere, and
    it keeps a network's traffic the same no matter which other networks are
    selected or in which order.
    """
    digest = hashlib.sha256(f"{seed}:{network_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def load_synthetic(
    dataset: Dataset,
    networks: list,
    start: datetime,
    end: datetime,
    interval_seconds: int,
    seed: int,
    include_spikes: bool = True,
) -> dict[int, int]:
    """
    Generate traffic for the given EXISTING networks and store it on `dataset`.

    The window is [start, end): `start` is included and `end` is not, so a
    30-day window at 300 s yields 8,640 records per network.

    Returns {network_id: records_created}. Nothing is written unless every
    network succeeds (single transaction).
    """
    if dataset.aggregation_interval_seconds != interval_seconds:
        raise IntervalMismatch(
            "The aggregation interval must match the dataset's configured interval "
            f"({dataset.aggregation_interval_seconds} seconds)."
        )

    expected = math.ceil((end - start).total_seconds() / interval_seconds) * len(networks)
    if expected > settings.MAX_SYNTHETIC_ROWS:
        raise TooManyRows(
            f"This request would create {expected} rows; the limit is {settings.MAX_SYNTHETIC_ROWS}."
        )
    config = GeneratorConfig() if include_spikes else GeneratorConfig(spike_probability=0.0)

    with transaction.atomic():
        # Never silently append to, or overwrite, data that is already there.
        taken = list(
            dataset.traffic_records.filter(network__in=networks)
            .values_list("network_id", flat=True)
            .distinct()
        )
        if taken:
            raise DuplicateGeneration(sorted(taken))

        created: dict[int, int] = {}
        for network in networks:
            rows = generate_synthetic_traffic(
                start, end, interval_seconds, network_seed(seed, network.id), config
            )
            TrafficRecord.objects.bulk_create(
                (
                    TrafficRecord(
                        dataset=dataset,
                        network=network,
                        source_label=TrafficRecord.SourceLabel.SYNTHETIC,
                        **row,
                    )
                    for row in rows
                ),
                batch_size=2000,
            )
            created[network.id] = len(rows)

        # row_count keeps its existing meaning: all records in the dataset.
        dataset.row_count = dataset.traffic_records.count()
        dataset.status = Dataset.Status.IMPORTED
        dataset.imported_at = timezone.now()
        dataset.error_summary = ""
        dataset.save(update_fields=["row_count", "status", "imported_at", "error_summary"])
    return created
