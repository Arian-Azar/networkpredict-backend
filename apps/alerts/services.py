from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.common.exceptions import Conflict

from .models import Alert

#This
def severity_for(predicted_mbps: float, capacity_mbps: float) -> str | None:
    if predicted_mbps >= capacity_mbps:
        return Alert.Severity.CRITICAL
    if predicted_mbps >= capacity_mbps * settings.ALERT_WARNING_FRACTION:
        return Alert.Severity.WARNING
    return None


def evaluate_prediction(prediction) -> Alert | None:
    capacity = prediction.network.capacity_threshold_mbps
    if not capacity:
        return None
    capacity = float(capacity)
    severity = severity_for(prediction.predicted_mbps, capacity)
    if severity is None:
        return None
    with transaction.atomic():
        alert, created = Alert.objects.select_for_update().get_or_create(
            network=prediction.network,
            target_timestamp=prediction.target_timestamp,
            defaults={
                "prediction": prediction,
                "threshold_mbps": capacity,
                "triggered_mbps": prediction.predicted_mbps,
                "severity": severity,
            },
        )
        escalates = (
            not created
            and alert.status != Alert.Status.RESOLVED
            and alert.severity == Alert.Severity.WARNING
            and severity == Alert.Severity.CRITICAL
        )
        if escalates:
            alert.prediction = prediction
            alert.threshold_mbps = capacity
            alert.triggered_mbps = prediction.predicted_mbps
            alert.severity = severity
            alert.save(update_fields=["prediction", "threshold_mbps", "triggered_mbps", "severity"])
    return alert


def transition(alert_id: int, target: str, user) -> Alert:
    allowed = {
        Alert.Status.ACKNOWLEDGED: {Alert.Status.OPEN},
        Alert.Status.RESOLVED: {Alert.Status.OPEN, Alert.Status.ACKNOWLEDGED},
    }
    with transaction.atomic():
        alert = Alert.objects.select_for_update().get(pk=alert_id)
        if alert.status not in allowed[target]:
            raise Conflict(f"An alert that is {alert.status} cannot become {target}.")
        prefix = "acknowledged" if target == Alert.Status.ACKNOWLEDGED else "resolved"
        alert.status = target
        setattr(alert, f"{prefix}_by", user)
        setattr(alert, f"{prefix}_at", timezone.now())
        alert.save(update_fields=["status", f"{prefix}_by", f"{prefix}_at"])
    return alert
