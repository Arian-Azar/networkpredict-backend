import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from ..models import MLExperiment

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3


def claim_next_experiment() -> MLExperiment | None:
    with transaction.atomic():
        experiment = (
            MLExperiment.objects.select_for_update(skip_locked=True)
            .filter(status=MLExperiment.Status.QUEUED)
            .order_by("created_at", "id")
            .first()
        )
        if experiment is None:
            return None
        experiment.status = MLExperiment.Status.RUNNING
        experiment.started_at = timezone.now()
        experiment.save(update_fields=["status", "started_at"])
    return experiment


def recover_stale_experiments(stale_after: timedelta) -> int:
    with transaction.atomic():
        stale = list(
            MLExperiment.objects.select_for_update(skip_locked=True).filter(
                status=MLExperiment.Status.RUNNING, started_at__lt=timezone.now() - stale_after
            )
        )
        for experiment in stale:
            if experiment.attempt_count < MAX_ATTEMPTS:
                experiment.status = MLExperiment.Status.QUEUED
            else:
                experiment.status = MLExperiment.Status.FAILED
                experiment.failure_reason = "The worker stopped repeatedly while training."
                experiment.completed_at = timezone.now()
            experiment.save(update_fields=["status", "failure_reason", "completed_at"])
            logger.warning("Recovered stale experiment %s as %s", experiment.pk, experiment.status)
    return len(stale)
