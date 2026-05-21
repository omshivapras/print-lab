"""
Alt Print – Celery Workers
Background tasks:
- auto_delete_expired_files: runs every hour, deletes files past 7-day TTL
- cleanup_orphan_files: runs daily, removes S3 files with no DB record
- send_order_notification: async notification dispatch
"""

from celery import Celery
from celery.schedules import crontab
from app.config.settings import get_settings

settings = get_settings()

# ── Celery App ────────────────────────────────────────────────────────────────

celery_app = Celery(
    "altprint",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Kolkata",
    enable_utc=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
)

# ── Periodic Schedule ─────────────────────────────────────────────────────────

celery_app.conf.beat_schedule = {
    # Run every hour at :00 to delete expired files
    "auto-delete-expired-files": {
        "task": "app.workers.tasks.auto_delete_expired_files",
        "schedule": crontab(minute=0),
    },
    # Run at 2:00 AM daily to clean orphaned S3 files
    "cleanup-orphan-s3-files": {
        "task": "app.workers.tasks.cleanup_orphan_files",
        "schedule": crontab(hour=2, minute=0),
    },
}
