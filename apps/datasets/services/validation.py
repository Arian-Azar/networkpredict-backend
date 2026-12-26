"""File-upload validation for CSV dataset uploads (Section 4/15 of the proposal)."""

from __future__ import annotations

MAX_UPLOAD_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB
ALLOWED_EXTENSIONS = (".csv",)


def validate_csv_upload(uploaded_file) -> list[str]:
    """
    Returns a list of validation error messages (empty if the file is
    acceptable). Checked defensively before the file is ever parsed as CSV.
    """
    errors: list[str] = []

    name = getattr(uploaded_file, "name", "")
    if not name.lower().endswith(ALLOWED_EXTENSIONS):
        errors.append(f"Only {', '.join(ALLOWED_EXTENSIONS)} files are accepted.")

    size = getattr(uploaded_file, "size", None)
    if size is not None and size > MAX_UPLOAD_SIZE_BYTES:
        errors.append(f"File exceeds the {MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)} MB upload limit.")

    content_type = getattr(uploaded_file, "content_type", None)
    if content_type and content_type not in ("text/csv", "application/vnd.ms-excel", "application/octet-stream"):
        errors.append(f"Unexpected content type: {content_type}.")

    return errors
