"""Celery entry point for scheduled jobs (only needed when running Celery beat)."""

from __future__ import annotations

from src.services.scheduler import run_due_jobs
from src.workers import run_async
from src.workers.celery_app import celery_app


@celery_app.task(name="prism-jobs.run_due")
def run_due() -> None:
    """Run whatever is due; safe alongside the API's in-process scheduler."""
    run_async(run_due_jobs)
