"""
Alt Print – Celery Task Definitions
All background/scheduled tasks.
"""

import logging
from datetime import datetime, timezone

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.workers.tasks.auto_delete_expired_files", bind=True, max_retries=3)
def auto_delete_expired_files(self):
    """
    Hourly task: Find all files past their delete_after date and:
    1. Delete from S3/R2
    2. Mark as deleted in MongoDB

    MongoDB TTL index handles DB-level deletion automatically,
    but this task ensures S3 files are also cleaned up.
    """
    import asyncio
    from motor.motor_asyncio import AsyncIOMotorClient
    from app.config.settings import get_settings

    settings = get_settings()

    async def _run():
        client = AsyncIOMotorClient(settings.MONGODB_URL)
        db = client[settings.MONGODB_DB_NAME]

        now = datetime.now(timezone.utc)
        # Find files past their TTL that haven't been deleted yet
        cursor = db.files.find({
            "delete_after": {"$lte": now},
            "is_deleted": False,
        })

        deleted_count = 0
        async for doc in cursor:
            try:
                # Import here to avoid circular import at module load
                import boto3
                from botocore.config import Config

                s3 = boto3.client(
                    "s3",
                    aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
                    aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
                    region_name=settings.AWS_REGION,
                    config=Config(signature_version="s3v4"),
                    **({"endpoint_url": settings.S3_ENDPOINT_URL} if settings.S3_ENDPOINT_URL else {}),
                )

                s3.delete_object(Bucket=settings.S3_BUCKET_NAME, Key=doc["s3_key"])
                logger.info("Deleted S3 file: %s", doc["s3_key"])

            except Exception as e:
                logger.warning("Failed to delete S3 file %s: %s", doc.get("s3_key"), e)

            # Mark deleted in DB regardless
            await db.files.update_one(
                {"_id": doc["_id"]},
                {"$set": {"is_deleted": True}},
            )
            deleted_count += 1

        client.close()
        logger.info("Auto-delete task: removed %d expired files", deleted_count)
        return {"deleted": deleted_count}

    try:
        loop = asyncio.new_event_loop()
        result = loop.run_until_complete(_run())
        loop.close()
        return result
    except Exception as exc:
        logger.error("auto_delete_expired_files failed: %s", exc)
        raise self.retry(exc=exc, countdown=300)  # retry after 5 min


@celery_app.task(name="app.workers.tasks.cleanup_orphan_files", bind=True)
def cleanup_orphan_files(self):
    """
    Daily task: List all S3 objects and cross-reference with DB.
    Any S3 file without a DB record is deleted (orphan cleanup).
    Protects against crash-mid-upload scenarios.
    """
    import asyncio
    from motor.motor_asyncio import AsyncIOMotorClient
    from app.config.settings import get_settings

    settings = get_settings()

    async def _run():
        client = AsyncIOMotorClient(settings.MONGODB_URL)
        db = client[settings.MONGODB_DB_NAME]

        # Get all known S3 keys from DB
        db_keys = set()
        async for doc in db.files.find({}, {"s3_key": 1}):
            db_keys.add(doc["s3_key"])

        # List all S3 objects
        import boto3
        from botocore.config import Config

        s3 = boto3.client(
            "s3",
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
            region_name=settings.AWS_REGION,
            config=Config(signature_version="s3v4"),
            **({"endpoint_url": settings.S3_ENDPOINT_URL} if settings.S3_ENDPOINT_URL else {}),
        )

        orphans = []
        paginator = s3.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=settings.S3_BUCKET_NAME):
            for obj in page.get("Contents", []):
                if obj["Key"] not in db_keys:
                    orphans.append(obj["Key"])

        # Delete orphans
        for key in orphans:
            try:
                s3.delete_object(Bucket=settings.S3_BUCKET_NAME, Key=key)
                logger.info("Deleted orphan S3 file: %s", key)
            except Exception as e:
                logger.warning("Failed to delete orphan %s: %s", key, e)

        client.close()
        logger.info("Orphan cleanup: removed %d orphan S3 files", len(orphans))
        return {"orphans_deleted": len(orphans)}

    loop = asyncio.new_event_loop()
    result = loop.run_until_complete(_run())
    loop.close()
    return result


@celery_app.task(name="app.workers.tasks.send_order_notification")
def send_order_notification(user_id: str, order_id: str, status: str, message: str):
    """
    Async notification task. Stores notification in DB.
    In production, this would also push via FCM (Android) / APNs (iOS).
    """
    import asyncio
    from motor.motor_asyncio import AsyncIOMotorClient
    from app.config.settings import get_settings
    from datetime import datetime, timezone

    settings = get_settings()

    async def _run():
        client = AsyncIOMotorClient(settings.MONGODB_URL)
        db = client[settings.MONGODB_DB_NAME]

        notification = {
            "user_id": user_id,
            "order_id": order_id,
            "title": f"Order Update: {status.replace('_', ' ').title()}",
            "body": message,
            "is_read": False,
            "created_at": datetime.now(timezone.utc),
        }
        await db.notifications.insert_one(notification)
        client.close()
        logger.info("Notification stored for user %s, order %s", user_id, order_id)

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_run())
    loop.close()
