"""Celery application, queues, and Beat schedule."""

from celery import Celery

from src.config.settings import get_settings

settings = get_settings()

celery_app = Celery(
    "prism",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_default_retry_delay=60,
    task_routes={
        "prism-sync.*": {"queue": "prism-sync"},
        "prism-jobs.*": {"queue": "prism-jobs"},
    },
)

# One beat entry: src/services/scheduler.py decides what is due, and its claim table keeps
# this from repeating work the API's own scheduler already did.
celery_app.conf.beat_schedule = {
    "run-due-jobs": {"task": "prism-jobs.run_due", "schedule": 60.0},
}

celery_app.autodiscover_tasks(["src.workers"], force=True)

# Register tasks defined with shared_task / explicit modules
from src.workers import (  # noqa: E402, F401
    jobs_worker,
    sync_worker,
)
