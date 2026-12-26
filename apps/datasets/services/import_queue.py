import logging
from pathlib import Path

from django.core.files.storage import default_storage
from django.db import transaction

from ..models import Dataset
from .cesnet_importer import import_cesnet_csv
from .csv_importer import import_uploaded_csv
from .sources import default_times_path, resolve_source

logger = logging.getLogger(__name__)


def queue_import(dataset: Dataset, source: dict) -> None:
    dataset.import_source = source
    dataset.status = Dataset.Status.VALIDATED
    dataset.error_summary = ""
    dataset.save(update_fields=["import_source", "status", "error_summary"])


def _run(dataset: Dataset) -> dict:
    source = dataset.import_source
    path = (
        resolve_source(source["path"])
        if source["origin"] == "server"
        else Path(default_storage.path(source["path"]))
    )
    if dataset.source_type != Dataset.SourceType.CESNET:
        return import_uploaded_csv(path, dataset)

    times = source.get("times_path")
    stats = import_cesnet_csv(
        path,
        dataset,
        times_path=resolve_source(times) if times else default_times_path(dataset.aggregation_interval_seconds),
        entity=source.get("entity"),
    )
    if stats.missing_required_columns:
        dataset.error_summary = f"Missing required columns: {', '.join(stats.missing_required_columns)}."
    elif not dataset.traffic_records.exists():
        dataset.status = Dataset.Status.FAILED
        dataset.error_summary = "No valid rows were found."
    return stats.as_dict()


def process_next_import() -> Dataset | None:
    with transaction.atomic():
        dataset = (
            Dataset.objects.select_for_update(skip_locked=True)
            .exclude(import_source={})
            .order_by("created_at")
            .first()
        )
        if dataset is None:
            return None
        try:
            with transaction.atomic():
                dataset.import_summary = _run(dataset)
        except Exception as error:
            logger.exception("Import failed for dataset %s", dataset.pk)
            dataset.refresh_from_db()
            dataset.status = Dataset.Status.FAILED
            dataset.error_summary = (
                str(error) if isinstance(error, ValueError) else "The file could not be imported."
            )[:500]
        dataset.import_source = {}
        dataset.save(update_fields=["import_source", "import_summary", "status", "error_summary"])
    return dataset
