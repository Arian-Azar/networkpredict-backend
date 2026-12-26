import logging
from datetime import datetime, timedelta, timezone

from django.core.files.storage import default_storage
from django.db import transaction
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, ErrorDetail, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from apps.accounts.permissions import IsAnalystOrAdminForWriteElseReadOnly
from apps.common.exceptions import Conflict
from apps.common.params import choice_param
from apps.predictions.services import backfill_actuals

from .models import Dataset
from .serializers import (
    CsvUploadDatasetSerializer,
    DatasetSerializer,
    GenerateSyntheticDatasetSerializer,
    GenerateSyntheticSerializer,
    ImportCesnetSerializer,
    SyntheticGenerationResultSerializer,
)
from .services.csv_header import header_errors
from .services.import_queue import queue_import
from .services.sources import SourceNotAllowed, list_sources, resolve_source, store_upload
from .services.statistics import dataset_statistics
from .services.synthetic_loader import DuplicateGeneration, IntervalMismatch, TooManyRows, load_synthetic
from .services.validation import validate_csv_upload


logger = logging.getLogger(__name__)


class SyntheticGenerationFailed(APIException):
    status_code = 500
    default_detail = "Synthetic data generation failed. Please review the request and try again."
    default_code = "generation_failed"


def _generation_error(error, size_field: str):
    """Translate loader errors into API errors without leaking internals."""
    if isinstance(error, DuplicateGeneration):
        return Conflict(
            {
                "detail": "This dataset already contains traffic records for one or more selected networks.",
                "code": "dataset_network_data_exists",
            }
        )
    if isinstance(error, IntervalMismatch):
        return ValidationError(
            {"aggregation_interval_seconds": [ErrorDetail(str(error), code="aggregation_interval_mismatch")]}
        )
    return ValidationError({size_field: [str(error)]})


def _check_file(uploaded_file, source_type: str) -> None:
    errors = validate_csv_upload(uploaded_file) or header_errors(uploaded_file, source_type)
    if errors:
        raise ValidationError({"file": errors})


def _entity_name(uploaded_file) -> str:
    return uploaded_file.name.rsplit(".", 1)[0][:200]


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter("search", str),
            OpenApiParameter("status", str, enum=Dataset.Status.values),
            OpenApiParameter("source_type", str, enum=Dataset.SourceType.values),
        ]
    )
)
class DatasetViewSet(viewsets.ModelViewSet):
    queryset = Dataset.objects.select_related("created_by")
    serializer_class = DatasetSerializer
    permission_classes = [IsAnalystOrAdminForWriteElseReadOnly]

    def get_queryset(self):
        queryset = super().get_queryset()
        params = self.request.query_params
        if search := params.get("search"):
            queryset = queryset.filter(name__icontains=search)
        if value := choice_param(params, "status", Dataset.Status.values):
            queryset = queryset.filter(status=value)
        if value := choice_param(params, "source_type", Dataset.SourceType.values):
            queryset = queryset.filter(source_type=value)
        return queryset.order_by("-created_at", "-id")

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_destroy(self, instance):
        path = instance.file_reference
        instance.delete()
        if path:
            default_storage.delete(path)

    @extend_schema(
        operation_id="datasets_upload_new", request=CsvUploadDatasetSerializer, responses={201: DatasetSerializer}
    )
    @action(
        detail=False,
        methods=["post"],
        url_path="upload",
        url_name="upload-new",
        parser_classes=[MultiPartParser, FormParser],
    )
    def upload_new(self, request):
        """Register a CSV dataset and queue its import for the worker."""
        serializer = CsvUploadDatasetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        _check_file(data["file"], Dataset.SourceType.CSV_UPLOAD)

        with transaction.atomic():
            dataset = Dataset.objects.create(
                name=data["name"],
                source_type=Dataset.SourceType.CSV_UPLOAD,
                aggregation_interval_seconds=data["aggregation_interval_seconds"],
                created_by=request.user,
            )
            dataset.file_reference = store_upload(dataset.id, data["file"])
            dataset.save(update_fields=["file_reference"])
            queue_import(dataset, {"origin": "upload", "path": dataset.file_reference})
        return Response(DatasetSerializer(dataset).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        request={"multipart/form-data": {"type": "object", "properties": {"file": {"type": "string", "format": "binary"}}}},
        responses=DatasetSerializer,
    )
    @action(detail=True, methods=["post"], parser_classes=[MultiPartParser, FormParser])
    def upload(self, request, pk=None):
        """Attach a CSV file to an existing CSV or CESNET dataset."""
        dataset = self.get_object()
        if dataset.source_type == Dataset.SourceType.SYNTHETIC:
            raise ValidationError({"detail": "Synthetic datasets do not accept files."})
        uploaded_file = request.FILES.get("file")
        if uploaded_file is None:
            raise ValidationError({"file": ["This field is required."]})
        _check_file(uploaded_file, dataset.source_type)

        previous = dataset.file_reference
        entity = _entity_name(uploaded_file)
        dataset.file_reference = store_upload(dataset.id, uploaded_file)
        dataset.status = Dataset.Status.VALIDATED
        dataset.error_summary = ""
        dataset.import_summary = {"entity": entity}
        dataset.save(update_fields=["file_reference", "status", "error_summary", "import_summary"])
        if dataset.source_type == Dataset.SourceType.CSV_UPLOAD:
            queue_import(dataset, {"origin": "upload", "path": dataset.file_reference})
        if previous:
            default_storage.delete(previous)
        return Response(DatasetSerializer(dataset).data)

    @extend_schema(
        operation_id="datasets_generate_new",
        request=GenerateSyntheticDatasetSerializer,
        responses={201: SyntheticGenerationResultSerializer},
    )
    @action(detail=False, methods=["post"], url_path="generate-synthetic", url_name="generate-new")
    def generate_new(self, request):
        """
        Create a synthetic dataset and fill it with traffic for EXISTING networks.

        Synchronous (bounded by MAX_SYNTHETIC_ROWS). Never creates networks.
        Window convention: [end - duration_days, end), end defaults to now
        floored to the interval, so 30 days at 300 s is 8,640 records per network.
        """
        serializer = GenerateSyntheticDatasetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        interval = data["aggregation_interval_seconds"]
        end = data.get("end") or datetime.fromtimestamp(
            int(datetime.now(timezone.utc).timestamp()) // interval * interval, timezone.utc
        )
        start = end - timedelta(days=data["duration_days"])

        dataset = Dataset.objects.create(
            name=data["name"],
            source_type=Dataset.SourceType.SYNTHETIC,
            aggregation_interval_seconds=interval,
            created_by=request.user,
        )
        try:
            created = load_synthetic(
                dataset,
                data["networks"],
                start,
                end,
                interval,
                data["random_seed"],
                data["include_traffic_spikes"],
            )
        except (TooManyRows, IntervalMismatch, DuplicateGeneration) as error:
            dataset.delete()  # the request failed validation; leave no empty dataset behind
            raise _generation_error(error, "duration_days") from error
        except Exception as error:
            # load_synthetic is one transaction, so nothing partial remains.
            logger.exception("Synthetic generation failed for dataset %s", dataset.pk)
            dataset.status = Dataset.Status.FAILED
            dataset.error_summary = "Synthetic data generation failed."
            dataset.save(update_fields=["status", "error_summary"])
            raise SyntheticGenerationFailed() from error

        dataset.refresh_from_db()
        networks = data["networks"]
        body = {
            "dataset_id": dataset.id,
            "status": dataset.status,
            "networks": [
                {"id": network.id, "name": network.name, "records_created": created[network.id]}
                for network in networks
            ],
            "total_records_created": sum(created.values()),
            "total_records": dataset.row_count,
            "duration_days": data["duration_days"],
            "aggregation_interval_seconds": interval,
            "random_seed": data["random_seed"],
            "include_traffic_spikes": data["include_traffic_spikes"],
            "start": start,
            "end": end,
            "dataset": dataset,
        }
        return Response(SyntheticGenerationResultSerializer(body).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=GenerateSyntheticSerializer, responses=DatasetSerializer)
    @action(detail=True, methods=["post"], url_path="generate-synthetic")
    def generate_synthetic(self, request, pk=None):
        """Populate an existing synthetic dataset for one existing network (409 if it already has data)."""
        dataset = self.get_object()
        if dataset.source_type != Dataset.SourceType.SYNTHETIC:
            raise ValidationError({"detail": "generate-synthetic is only valid for synthetic datasets."})
        serializer = GenerateSyntheticSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        params = serializer.validated_data
        try:
            created = load_synthetic(
                dataset,
                [params["network"]],
                params["start"],
                params["end"],
                params["interval_seconds"],
                params["seed"],
                params["include_spikes"],
            )
        except (TooManyRows, IntervalMismatch, DuplicateGeneration) as error:
            raise _generation_error(error, "end") from error
        except Exception as error:
            logger.exception("Synthetic generation failed for dataset %s", dataset.pk)
            raise SyntheticGenerationFailed() from error
        backfill_actuals()
        dataset.refresh_from_db()
        return Response({"rows_generated": sum(created.values()), "dataset": DatasetSerializer(dataset).data})

    @extend_schema(responses={200: {"type": "array", "items": {"type": "string"}}})
    @action(detail=False, methods=["get"], url_path="cesnet-sources", pagination_class=None)
    def cesnet_sources(self, request):
        """CSV files available in the server's configured CESNET directory."""
        if not request.user.can_manage():
            self.permission_denied(request)
        return Response(list_sources())

    @extend_schema(request=ImportCesnetSerializer, responses={202: DatasetSerializer})
    @action(detail=True, methods=["post"], url_path="import-cesnet")
    def import_cesnet(self, request, pk=None):
        """Queue a CESNET import from a server file or the attached upload."""
        dataset = self.get_object()
        if dataset.source_type != Dataset.SourceType.CESNET:
            raise ValidationError({"detail": "import-cesnet is only valid for CESNET datasets."})
        serializer = ImportCesnetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        params = serializer.validated_data

        if relative := params.get("file_path"):
            try:
                resolve_source(relative)
                if times := params.get("times_path"):
                    resolve_source(times)
            except SourceNotAllowed as error:
                raise ValidationError({"file_path": [str(error)]}) from error
            source = {
                "origin": "server",
                "path": relative,
                "times_path": params.get("times_path"),
                "entity": relative.rsplit("/", 1)[-1].rsplit(".", 1)[0],
            }
        elif dataset.file_reference:
            source = {
                "origin": "upload",
                "path": dataset.file_reference,
                "entity": dataset.import_summary.get("entity"),
            }
        else:
            raise ValidationError({"file_path": ["Upload a file or choose a server source."]})

        queue_import(dataset, source)
        return Response(DatasetSerializer(dataset).data, status=status.HTTP_202_ACCEPTED)

    @extend_schema(responses={200: {"type": "object"}})
    @action(detail=True, methods=["get"])
    def statistics(self, request, pk=None):
        return Response(dataset_statistics(self.get_object()))
