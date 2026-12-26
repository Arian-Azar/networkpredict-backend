import csv
import io

from ..models import Dataset
from .cesnet_importer import DEFAULT_COLUMN_MAPPING

UPLOAD_COLUMNS = ("timestamp", "network", "bytes_in", "bytes_out")


def read_header(uploaded_file) -> list[str]:
    first_line = uploaded_file.readline()
    uploaded_file.seek(0)
    text = first_line.decode("utf-8-sig")
    return [column.strip() for column in next(csv.reader(io.StringIO(text)), [])]


def header_errors(uploaded_file, source_type: str) -> list[str]:
    try:
        columns = set(read_header(uploaded_file))
    except (UnicodeDecodeError, csv.Error):
        return ["The file is not a valid UTF-8 CSV."]

    if source_type == Dataset.SourceType.CESNET:
        if {"n_bytes", "dir_ratio_bytes"} <= columns and columns & {"time", "id_time"}:
            return []
        missing = [c for c in DEFAULT_COLUMN_MAPPING.required_columns() if c not in columns]
    else:
        missing = [c for c in UPLOAD_COLUMNS if c not in columns]
    return [f"Missing required columns: {', '.join(missing)}."] if missing else []
