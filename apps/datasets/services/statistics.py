from django.db.models import Count, Max, Min, Sum

from ..models import Dataset


def dataset_statistics(dataset: Dataset) -> dict:
    records = dataset.traffic_records
    totals = records.aggregate(
        rows=Count("id"),
        start=Min("timestamp"),
        end=Max("timestamp"),
        bytes_in=Sum("bytes_in"),
        bytes_out=Sum("bytes_out"),
    )
    per_network = list(
        records.order_by()
        .values("network_id", "network__name")
        .annotate(rows=Count("id"), start=Min("timestamp"), end=Max("timestamp"))
        .order_by("network__name")
    )
    interval = dataset.aggregation_interval_seconds
    missing = sum(
        max(0, int((item["end"] - item["start"]).total_seconds() // interval) + 1 - item["rows"])
        for item in per_network
    )
    return {
        "row_count": totals["rows"],
        "network_count": len(per_network),
        "start": totals["start"],
        "end": totals["end"],
        "total_bytes_in": totals["bytes_in"] or 0,
        "total_bytes_out": totals["bytes_out"] or 0,
        "missing_intervals": missing,
        "networks": [f"{item['network__name']} ({item['rows']})" for item in per_network[:50]],
        "last_import": dataset.import_summary,
    }
