import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.storage import default_storage

TIMES_FILES = {600: "times_10_minutes.csv", 3600: "times_1_hour.csv", 86400: "times_1_day.csv"}
MAX_LISTED_FILES = 500


class SourceNotAllowed(ValueError):
    pass


def resolve_source(relative: str) -> Path:
    root = Path(settings.CESNET_SOURCE_ROOT).resolve()
    candidate = (root / relative).resolve()
    if root not in candidate.parents or candidate.suffix.lower() != ".csv" or not candidate.is_file():
        raise SourceNotAllowed("The file is not available in the CESNET source directory.")
    return candidate


def list_sources() -> list[str]:
    root = Path(settings.CESNET_SOURCE_ROOT)
    if not root.is_dir():
        return []
    found = []
    for path in sorted(root.rglob("*.csv")):
        if path.name.startswith("times_") or path.name in ("identifiers.csv", "ids_relationship.csv"):
            continue
        found.append(path.relative_to(root).as_posix())
        if len(found) >= MAX_LISTED_FILES:
            break
    return found


def default_times_path(interval_seconds: int) -> Path | None:
    name = TIMES_FILES.get(interval_seconds)
    if not name:
        return None
    root = Path(settings.CESNET_SOURCE_ROOT)
    return next(iter(sorted(root.rglob(name))), None) if root.is_dir() else None


def store_upload(dataset_id: int, uploaded_file) -> str:
    return default_storage.save(f"datasets/{dataset_id}/{uuid.uuid4().hex}.csv", uploaded_file)
