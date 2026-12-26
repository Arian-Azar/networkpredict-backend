"""
Database-backed worker for queued dataset imports and MLExperiments. No
Celery or broker: row locks make it safe to run more than one instance.
"""

import signal
import time
from datetime import timedelta

from django.core.management.base import BaseCommand

from apps.datasets.services.import_queue import process_next_import
from apps.ml_pipeline.services.queue import claim_next_experiment, recover_stale_experiments
from apps.ml_pipeline.services.training import TrainingFailed, run_experiment
from apps.predictions.services import backfill_actuals


class Command(BaseCommand):
    help = "Processes queued dataset imports and ML experiments."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Drain the queue, then exit.")
        parser.add_argument("--poll-interval", type=float, default=5.0)
        parser.add_argument("--stale-after", type=int, default=60, help="Minutes.")

    def handle(self, *args, **options):
        self._stopping = False
        if not options["once"]:
            signal.signal(signal.SIGINT, self._stop)
            signal.signal(signal.SIGTERM, self._stop)

        while not self._stopping:
            recover_stale_experiments(timedelta(minutes=options["stale_after"]))
            worked = self._import_one()
            worked = self._train_one() or worked
            if worked:
                continue
            if options["once"]:
                return
            time.sleep(options["poll_interval"])

    def _stop(self, *_):
        self.stdout.write("Stopping after the current job.")
        self._stopping = True

    def _import_one(self) -> bool:
        dataset = process_next_import()
        if dataset is None:
            return False
        self.stdout.write(f"Dataset {dataset.pk} import finished: {dataset.status}.")
        backfill_actuals()
        return True

    def _train_one(self) -> bool:
        experiment = claim_next_experiment()
        if experiment is None:
            return False
        self.stdout.write(f"Training experiment {experiment.pk}...")
        try:
            run_experiment(experiment)
            self.stdout.write(self.style.SUCCESS(f"Experiment {experiment.pk} completed."))
        except TrainingFailed as exc:
            self.stdout.write(self.style.ERROR(f"Experiment {experiment.pk} failed: {exc}"))
        except Exception as exc:
            self.stdout.write(self.style.ERROR(f"Experiment {experiment.pk} errored: {type(exc).__name__}"))
        return True
