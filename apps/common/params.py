from datetime import datetime, timedelta, timezone
#This
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import ValidationError

WINDOWS = {"24h": timedelta(hours=24), "7d": timedelta(days=7), "30d": timedelta(days=30)}


def datetime_param(params, name: str) -> datetime | None:
    raw = params.get(name)
    if not raw:
        return None
    try:
        value = parse_datetime(raw)
    except ValueError:
        value = None
    if value is None:
        raise ValidationError({name: ["Use an ISO 8601 timestamp with a timezone."]})
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def int_param(params, name: str) -> int | None:
    raw = params.get(name)
    if not raw:
        return None
    if not raw.isdigit():
        raise ValidationError({name: ["Use a positive integer identifier."]})
    return int(raw)


def window_param(params) -> timedelta | None:
    raw = params.get("window")
    if not raw:
        return None
    if raw not in WINDOWS:
        raise ValidationError({"window": [f"Use one of: {', '.join(WINDOWS)}."]})
    return WINDOWS[raw]


def choice_param(params, name: str, choices) -> str | None:
    raw = params.get(name)
    if not raw:
        return None
    if raw not in choices:
        raise ValidationError({name: [f"Use one of: {', '.join(choices)}."]})
    return raw
