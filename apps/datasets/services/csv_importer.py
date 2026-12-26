import pandas as pd
from django.utils import timezone

from apps.networks.models import Network

from ..models import Dataset, TrafficRecord


def import_uploaded_csv(file_path, dataset: Dataset) -> dict:
    frame = pd.read_csv(file_path, encoding="utf-8-sig", skipinitialspace=True)
    frame.columns = [str(column).strip() for column in frame.columns]
    processed = len(frame)

    frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True, errors="coerce", format="ISO8601")
    frame["network"] = frame["network"].fillna("").astype(str).str.strip().str[:255]
    for column in ("bytes_in", "bytes_out", "packets", "flows"):
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")

    valid = (
        frame["timestamp"].notna()
        & (frame["network"] != "")
        & frame["bytes_in"].between(0, 2**62)
        & frame["bytes_out"].between(0, 2**62)
    )
    frame = frame[valid]

    networks = {
        name: Network.objects.get_or_create(name=name)[0] for name in frame["network"].unique()
    }

    def optional(row, column):
        value = getattr(row, column, None)
        return None if value is None or pd.isna(value) or value < 0 else int(value)

    before = dataset.traffic_records.count()
    TrafficRecord.objects.bulk_create(
        (
            TrafficRecord(
                dataset=dataset,
                network=networks[row.network],
                timestamp=row.timestamp.to_pydatetime(),
                bytes_in=int(row.bytes_in),
                bytes_out=int(row.bytes_out),
                packets=optional(row, "packets"),
                flows=optional(row, "flows"),
                source_label=TrafficRecord.SourceLabel.CSV_UPLOAD,
            )
            for row in frame.itertuples(index=False)
        ),
        batch_size=2000,
        ignore_conflicts=True,
    )
    total = dataset.traffic_records.count()

    dataset.row_count = total
    dataset.status = Dataset.Status.IMPORTED if total else Dataset.Status.FAILED
    dataset.error_summary = "" if total else "No valid rows were found."
    dataset.imported_at = timezone.now() if total else None
    dataset.save(update_fields=["row_count", "status", "error_summary", "imported_at"])
    return {
        "rows_processed": processed,
        "rows_accepted": total - before,
        "rows_rejected": processed - len(frame),
        "duplicate_rows": len(frame) - (total - before),
    }
