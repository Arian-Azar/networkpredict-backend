from datetime import datetime, timedelta

from django.db import transaction

from apps.alerts.services import evaluate_prediction
from apps.datasets.models import TrafficRecord
from apps.ml_pipeline.models import MLExperiment, ModelArtifact
from apps.ml_pipeline.services.feature_engineering import build_features
from apps.ml_pipeline.services.serialization import load_model
from apps.ml_pipeline.services.training import prepare_frame
from apps.networks.models import Network

from .models import Prediction


class ForecastError(ValueError):
    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


def bytes_to_mbps(value: float, interval_seconds: int) -> float:
    return value * 8 / interval_seconds / 1_000_000


def _latest_features(artifact: ModelArtifact, origin: datetime | None):
    experiment = artifact.experiment
    frame, load_stats, _ = prepare_frame(experiment.dataset, experiment.network)
    if origin is not None:
        frame = frame[frame.index <= origin]
    if frame.empty:
        raise ForecastError("forecast_origin", "There is no observation at or before this time.")
    feature_set = build_features(
        frame,
        packets_available=load_stats.packets_available,
        flows_available=load_stats.flows_available,
        include_target=False,
    )
    rows = feature_set.dataframe
    actual_origin = frame.index[-1]
    if origin is not None and actual_origin != origin:
        raise ForecastError("forecast_origin", "There is no observation at this exact time.")
    if rows.empty or rows.index[-1] != actual_origin:
        raise ForecastError("network", "Not enough uninterrupted recent history to forecast.")
    missing = [column for column in artifact.feature_schema if column not in rows.columns]
    if missing:
        raise ForecastError("model_artifact", "The data no longer provides the features this model needs.")
    return rows.iloc[[-1]][artifact.feature_schema], actual_origin.to_pydatetime()


def create_forecast(
    artifact: ModelArtifact,
    network: Network,
    horizon_minutes: int,
    user,
    forecast_origin: datetime | None = None,
) -> tuple[Prediction, bool]:
    experiment = artifact.experiment
    if experiment.status != MLExperiment.Status.COMPLETED:
        raise ForecastError("model_artifact", "The experiment has not completed.")
    if experiment.network_id != network.id:
        raise ForecastError("network", "This model was trained on a different network.")
    interval = experiment.dataset.aggregation_interval_seconds
    step = interval * artifact.horizon_intervals
    if horizon_minutes * 60 != step:
        raise ForecastError("horizon_minutes", f"This model forecasts {step // 60} minutes ahead.")

    features, origin = _latest_features(artifact, forecast_origin)
    existing = Prediction.objects.filter(model_artifact=artifact, forecast_origin=origin).first()
    if existing:
        return existing, False

    predicted = max(0, int(round(float(load_model(artifact.file_path).predict(features)[0]))))
    target = origin + timedelta(seconds=step)
    with transaction.atomic():
        prediction, created = Prediction.objects.get_or_create(
            model_artifact=artifact,
            forecast_origin=origin,
            defaults={
                "network": network,
                "horizon_minutes": horizon_minutes,
                "target_timestamp": target,
                "predicted_value_bytes": predicted,
                "predicted_mbps": bytes_to_mbps(predicted, interval),
                "created_by": user,
            },
        )
        if created:
            evaluate_prediction(prediction)
    backfill_actuals(Prediction.objects.filter(pk=prediction.pk))
    prediction.refresh_from_db()
    return prediction, created


def backfill_actuals(queryset=None) -> int:
    pending = (queryset if queryset is not None else Prediction.objects.all()).filter(
        actual_value_bytes__isnull=True
    )
    updated = []
    for prediction in pending.select_related("model_artifact__experiment__dataset").iterator(chunk_size=500):
        dataset = prediction.model_artifact.experiment.dataset
        record = TrafficRecord.objects.filter(
            dataset=dataset, network_id=prediction.network_id, timestamp=prediction.target_timestamp
        ).first()
        if record is None:
            continue
        prediction.actual_value_bytes = record.bytes_in + record.bytes_out
        prediction.actual_mbps = bytes_to_mbps(prediction.actual_value_bytes, dataset.aggregation_interval_seconds)
        updated.append(prediction)
    Prediction.objects.bulk_update(updated, ["actual_value_bytes", "actual_mbps"], batch_size=500)
    return len(updated)
