"""
Alt Print – Audit Log Service
Immutable record of all admin control actions.
"""

from typing import Any, Optional
from app.core.database import get_db
from app.models.models import AuditLogModel, UserRole, utcnow


async def log_action(
    actor_id: str,
    actor_role: UserRole,
    action: str,
    target: str,
    payload: dict[str, Any] | None = None,
    ip_address: Optional[str] = None,
) -> None:
    record = AuditLogModel(
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        target=target,
        payload=payload or {},
        ip_address=ip_address,
        timestamp=utcnow(),
    )
    db = get_db()
    await db.audit_logs.insert_one(record.dict(by_alias=True, exclude_none=True))


async def get_audit_logs(
    actor_id: Optional[str] = None,
    action: Optional[str] = None,
    limit: int = 100,
    skip: int = 0,
) -> list[dict]:
    db = get_db()
    query: dict = {}
    if actor_id:
        query["actor_id"] = actor_id
    if action:
        query["action"] = action

    cursor = db.audit_logs.find(query).sort("timestamp", -1).skip(skip).limit(limit)
    docs = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        docs.append(doc)
    return docs
