from datetime import timedelta

from django.db.models import Sum

from apps.alerts.models import Alert
from apps.datasets.models import TrafficRecord
from apps.ml_pipeline.models import MLExperiment, ModelArtifact
from apps.networks.models import Network
from apps.predictions.models import Prediction
from apps.predictions.services import bytes_to_mbps

MAX_POINTS = 2000


def _scoped(queryset, network_id):
    return queryset.filter(network_id=network_id) if network_id is not None else queryset


def _traffic_series(network_id, window: timedelta | None):
    records = _scoped(TrafficRecord.objects.all(), network_id)
    newest = records.select_related("dataset").order_by("-timestamp", "-dataset_id").first()
    if newest is None:
        return None, [], False
    records = records.filter(dataset_id=newest.dataset_id)
    if window:
        records = records.filter(timestamp__gt=newest.timestamp - window)
    grouped = list(
        records.order_by()
        .values("timestamp")
        .annotate(total_in=Sum("bytes_in"), total_out=Sum("bytes_out"))
        .order_by("-timestamp")[: MAX_POINTS + 1]
    )
    truncated = len(grouped) > MAX_POINTS
    return newest.dataset, grouped[:MAX_POINTS][::-1], truncated


def traffic(network_id, window) -> dict:
    dataset, series, truncated = _traffic_series(network_id, window)
    return {
        "dataset": dataset.id if dataset else None,
        "truncated": truncated,
        "points": [
            {"timestamp": item["timestamp"], "bytes_in": item["total_in"], "bytes_out": item["total_out"]}
            for item in series
        ],
    }


def summary(network_id, window) -> dict:
    dataset, series, _ = _traffic_series(network_id, window)
    rates = [
        bytes_to_mbps(item["total_in"] + item["total_out"], dataset.aggregation_interval_seconds) for item in series
    ]
    networks = Network.objects.all()
    if network_id is not None:
        networks = networks.filter(pk=network_id)
    forecast = _scoped(Prediction.objects.all(), network_id).order_by("-created_at", "-id").first()
    experiment = (
        _scoped(MLExperiment.objects.filter(status=MLExperiment.Status.COMPLETED), network_id)
        .order_by("-completed_at", "-id")
        .first()
    )
    return {
        "dataset": dataset.id if dataset else None,
        "total_networks": networks.count(),
        "active_networks": networks.filter(is_active=True).count(),
        "latest_traffic_bytes": series[-1]["total_in"] + series[-1]["total_out"] if series else None,
        "average_bandwidth_mbps": sum(rates) / len(rates) if rates else None,
        "peak_bandwidth_mbps": max(rates) if rates else None,
        "latest_forecast_mbps": forecast.predicted_mbps if forecast else None,
        "open_alerts": _scoped(Alert.objects.filter(status=Alert.Status.OPEN), network_id).count(),
        "latest_completed_experiment": (
            {"id": experiment.id, "completed_at": experiment.completed_at} if experiment else None
        ),
    }


def forecast(network_id, window) -> dict:
    if network_id is None:
        return {"points": [], "detail": "Select a network to see its forecasts."}
    predictions = Prediction.objects.filter(network_id=network_id)
    newest = predictions.order_by("-target_timestamp").first()
    if newest and window:
        predictions = predictions.filter(target_timestamp__gt=newest.target_timestamp - window)
    latest_by_target = {}
    for row in predictions.order_by("-target_timestamp", "-created_at", "-id").values(
        "target_timestamp", "predicted_mbps", "actual_mbps"
    ):
        latest_by_target.setdefault(row["target_timestamp"], row)
        if len(latest_by_target) >= MAX_POINTS:
            break
    return {"points": sorted(latest_by_target.values(), key=lambda row: row["target_timestamp"])}


def model_comparison(network_id) -> dict:
    experiment = (
        _scoped(MLExperiment.objects.filter(status=MLExperiment.Status.COMPLETED), network_id)
        .order_by("-completed_at", "-id")
        .first()
    )
    results = []
    if experiment:
        for artifact in ModelArtifact.objects.filter(
            experiment=experiment, horizon_intervals=min(experiment.horizons or [1])
        ).prefetch_related("evaluations"):
            for evaluation in artifact.evaluations.all():
                if evaluation.split == "validation":
                    results.append(
                        {
                            "algorithm": artifact.algorithm,
                            "mae": evaluation.mae,
                            "mse": evaluation.mse,
                            "rmse": evaluation.rmse,
                            "r2": evaluation.r2,
                        }
                    )
    return {
        "experiment": experiment.id if experiment else None,
        "split": "validation",
        "results": sorted(results, key=lambda row: row["rmse"]),
    }
