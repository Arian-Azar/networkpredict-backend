from django.db.models import ProtectedError
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

#This
class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "The resource is in a conflicting state."
    default_code = "conflict"


# Validation codes clients may map to their own (localised) messages. Other
# validation errors keep DRF's plain field -> messages shape.
CLIENT_VISIBLE_CODES = ("network_not_found", "network_inactive", "aggregation_interval_mismatch")


def _flatten_codes(codes):
    if isinstance(codes, dict):
        for value in codes.values():
            yield from _flatten_codes(value)
    elif isinstance(codes, list):
        for value in codes:
            yield from _flatten_codes(value)
    else:
        yield codes


def api_exception_handler(exc, context):
    if isinstance(exc, ProtectedError):
        return Response(
            {"detail": "Historical records depend on this item.", "code": "conflict"},
            status=status.HTTP_409_CONFLICT,
        )
    response = exception_handler(exc, context)
    if isinstance(exc, ValidationError) and response is not None and isinstance(response.data, dict):
        found = set(_flatten_codes(exc.get_codes()))
        code = next((item for item in CLIENT_VISIBLE_CODES if item in found), None)
        if code and "code" not in response.data:
            response.data["code"] = code
    return response
