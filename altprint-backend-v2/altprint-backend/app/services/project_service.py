"""
Alt Print – Project Verification Service
Handles college/office project uploads with shop verification.
Flow:
  User uploads → Shop verifies → Approved (print) OR Rejected (refund to wallet)
"""

from typing import Optional
from fastapi import HTTPException
from bson import ObjectId

from app.core.database import get_db
from app.models.new_models import (
    ProjectModel, ProjectStatus, BindingType, utcnow,
)
from app.schemas.new_schemas import (
    ProjectCreateRequest, ProjectVerifyRequest, ProjectStatusUpdate,
)
from app.services.wallet_service import credit_wallet


async def create_project(
    user_id: str,
    body: ProjectCreateRequest,
    estimated_price: float = 0.0,
) -> ProjectModel:
    """
    User submits a project for verification.
    Status starts as UPLOADED → shop moves to VERIFYING.
    """
    db = get_db()

    # Validate file ownership
    for fid in body.file_ids:
        doc = await db.files.find_one({
            "_id": ObjectId(fid),
            "user_id": user_id,
            "is_deleted": False,
        })
        if not doc:
            raise HTTPException(404, f"File {fid} not found or does not belong to you")

    project = ProjectModel(
        user_id=user_id,
        shop_id=body.shop_id,
        title=body.title,
        file_ids=body.file_ids,
        binding_type=body.binding_type,
        notes=body.notes,
        estimated_price=estimated_price,
        status=ProjectStatus.UPLOADED,
    )

    result = await db.projects.insert_one(
        project.dict(by_alias=True, exclude_none=True)
    )
    project.id = result.inserted_id

    # Notify shop admin via WebSocket
    try:
        from app.api.v1.endpoints.websocket import manager
        await manager.broadcast_to_shop(body.shop_id, {
            "event": "new_project_submission",
            "project_id": str(project.id),
            "title": body.title,
            "user_id": user_id,
        })
    except Exception:
        pass

    return project


async def verify_project(
    project_id: str,
    shop_admin_id: str,
    body: ProjectVerifyRequest,
) -> ProjectModel:
    """
    Shop admin verifies or rejects a project.

    If APPROVED:
    - Status → VERIFIED
    - Final price set by shop admin
    - User notified to make payment

    If REJECTED:
    - Status → REJECTED
    - If user already paid → refund to wallet
    - User notified with rejection reason
    """
    db = get_db()
    doc = await db.projects.find_one({"_id": ObjectId(project_id)})
    if not doc:
        raise HTTPException(404, "Project not found")

    project = ProjectModel(**doc)
    now = utcnow()

    if body.approved:
        # Approve project
        update = {
            "status": ProjectStatus.VERIFIED,
            "verification_note": body.note,
            "verified_by": shop_admin_id,
            "verified_at": now,
            "final_price": body.final_price or project.estimated_price,
            "updated_at": now,
        }
        await db.projects.update_one(
            {"_id": ObjectId(project_id)},
            {"$set": update},
        )

        # Notify user
        try:
            from app.api.v1.endpoints.websocket import manager
            await manager.broadcast_to_user(project.user_id, {
                "event": "project_verified",
                "project_id": project_id,
                "final_price": body.final_price or project.estimated_price,
                "message": "Your project has been verified! Please proceed to payment.",
            })
        except Exception:
            pass

    else:
        # Reject project
        update = {
            "status": ProjectStatus.REJECTED,
            "rejection_reason": body.rejection_reason or body.note,
            "verified_by": shop_admin_id,
            "verified_at": now,
            "updated_at": now,
        }

        # If user already paid, refund to wallet
        order = None
        if project.order_id:
            order = await db.orders.find_one({"_id": ObjectId(project.order_id)})

        if order and order.get("payment_status") == "paid":
            refund_amount = order["pricing"]["total"]
            await credit_wallet(
                user_id=project.user_id,
                amount=refund_amount,
                description=f"Refund for rejected project: {project.title}",
                order_id=project.order_id,
            )
            update["refund_issued"] = True
            update["refund_amount"] = refund_amount

        await db.projects.update_one(
            {"_id": ObjectId(project_id)},
            {"$set": update},
        )

        # Notify user
        try:
            from app.api.v1.endpoints.websocket import manager
            await manager.broadcast_to_user(project.user_id, {
                "event": "project_rejected",
                "project_id": project_id,
                "reason": body.rejection_reason,
                "refund_issued": update.get("refund_issued", False),
                "refund_amount": update.get("refund_amount", 0),
                "message": f"Your project was rejected. Reason: {body.rejection_reason}",
            })
        except Exception:
            pass

    updated = await db.projects.find_one({"_id": ObjectId(project_id)})
    return ProjectModel(**updated)


async def update_project_status(
    project_id: str,
    body: ProjectStatusUpdate,
    actor_id: str,
) -> ProjectModel:
    """Shop admin updates project status (printing → ready → delivered)."""
    db = get_db()
    now = utcnow()

    await db.projects.update_one(
        {"_id": ObjectId(project_id)},
        {"$set": {"status": body.status, "updated_at": now}},
    )

    doc = await db.projects.find_one({"_id": ObjectId(project_id)})
    project = ProjectModel(**doc)

    # Notify user
    try:
        from app.api.v1.endpoints.websocket import manager
        await manager.broadcast_to_user(project.user_id, {
            "event": "project_status_update",
            "project_id": project_id,
            "status": body.status,
            "note": body.note,
        })
    except Exception:
        pass

    return project


async def get_project(project_id: str, user_id: str) -> ProjectModel:
    db = get_db()
    doc = await db.projects.find_one({"_id": ObjectId(project_id)})
    if not doc:
        raise HTTPException(404, "Project not found")
    project = ProjectModel(**doc)
    # Users can only see their own; admins checked separately
    if project.user_id != user_id:
        raise HTTPException(403, "Access denied")
    return project


async def get_my_projects(user_id: str, limit: int = 20, skip: int = 0) -> list[dict]:
    db = get_db()
    cursor = db.projects.find(
        {"user_id": user_id}
    ).sort("created_at", -1).skip(skip).limit(limit)
    projects = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        projects.append(doc)
    return projects


async def get_shop_projects(
    shop_id: str,
    status: Optional[str] = None,
    limit: int = 50,
    skip: int = 0,
) -> list[dict]:
    """Shop admin gets all projects submitted to their shop."""
    db = get_db()
    query: dict = {"shop_id": shop_id}
    if status:
        query["status"] = status

    cursor = db.projects.find(query).sort("created_at", -1).skip(skip).limit(limit)
    projects = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        projects.append(doc)
    return projects
