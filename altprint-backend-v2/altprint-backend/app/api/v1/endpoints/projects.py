"""
Alt Print – Project Endpoints
College/office project upload with shop verification.
Flow: Upload → Verifying → Verified/Rejected → Print → Deliver
Rejected = wallet refund automatically.
"""

from fastapi import APIRouter, Depends, Query
from typing import Optional
from app.middleware.auth import get_current_user, require_shop_admin
from app.models.models import UserModel
from app.services.project_service import (
    create_project, verify_project, update_project_status,
    get_project, get_my_projects, get_shop_projects,
)
from app.schemas.new_schemas import (
    ProjectCreateRequest, ProjectResponse, ProjectVerifyRequest,
    ProjectStatusUpdate, MessageResponse,
)

router = APIRouter(prefix="/api/v1/projects", tags=["Projects"])


@router.post("/", response_model=ProjectResponse, status_code=201)
async def submit_project(
    body: ProjectCreateRequest,
    current_user: UserModel = Depends(get_current_user),
):
    """
    Submit a project for verification.
    Files must be uploaded first via /api/v1/files/upload.
    Shop admin will review and approve or reject.
    If rejected after payment → automatic wallet refund.
    """
    project = await create_project(str(current_user.id), body)
    return _to_response(project)


@router.get("/my-projects", response_model=list[dict])
async def list_my_projects(
    limit: int = Query(20, le=50),
    skip: int = Query(0),
    current_user: UserModel = Depends(get_current_user),
):
    """List all projects submitted by the current user."""
    return await get_my_projects(str(current_user.id), limit=limit, skip=skip)


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project_detail(
    project_id: str,
    current_user: UserModel = Depends(get_current_user),
):
    """Get project details and current verification status."""
    project = await get_project(project_id, str(current_user.id))
    return _to_response(project)


# ── Shop Admin: Verification ──────────────────────────────────────────────────

@router.get("/shop/{shop_id}", response_model=list[dict])
async def list_shop_projects(
    shop_id: str,
    status: Optional[str] = Query(None),
    limit: int = Query(50, le=200),
    skip: int = Query(0),
    actor: UserModel = Depends(require_shop_admin),
):
    """Shop admin views all projects submitted to their shop."""
    from app.middleware.auth import require_shop_ownership
    await require_shop_ownership(shop_id, actor)
    return await get_shop_projects(shop_id, status=status, limit=limit, skip=skip)


@router.post("/{project_id}/verify", response_model=ProjectResponse)
async def verify_project_endpoint(
    project_id: str,
    body: ProjectVerifyRequest,
    actor: UserModel = Depends(require_shop_admin),
):
    """
    Shop admin approves or rejects a project.

    Approve: set final_price, user gets notified to pay.
    Reject:  provide rejection_reason, wallet refund issued if already paid.
    """
    project = await verify_project(project_id, str(actor.id), body)
    return _to_response(project)


@router.patch("/{project_id}/status", response_model=ProjectResponse)
async def update_status(
    project_id: str,
    body: ProjectStatusUpdate,
    actor: UserModel = Depends(require_shop_admin),
):
    """Shop admin updates project status (printing → ready → delivered)."""
    project = await update_project_status(project_id, body, str(actor.id))
    return _to_response(project)


def _to_response(project) -> ProjectResponse:
    return ProjectResponse(
        project_id=str(project.id),
        title=project.title,
        status=project.status,
        binding_type=project.binding_type,
        file_ids=project.file_ids,
        estimated_price=project.estimated_price,
        final_price=project.final_price,
        verification_note=project.verification_note,
        rejection_reason=project.rejection_reason,
        refund_issued=project.refund_issued,
        refund_amount=project.refund_amount,
        notes=project.notes,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )
