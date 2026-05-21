"""
Alt Print – Super Admin Control API
Full platform control: shutdown, maintenance, emergency lock,
global feature flags, per-API disabling, audit logs, analytics.
All routes require super_admin JWT role.
"""

from typing import Optional
from fastapi import APIRouter, Depends, Request, HTTPException, Query
from app.middleware.auth import require_super_admin
from app.models.models import UserModel, FlagScope
from app.services.feature_flag_service import (
    get_system_config, update_system_config,
    set_flag, list_flags, delete_flag, get_active_features,
)
from app.services.audit_service import log_action, get_audit_logs
from app.services.pricing_service import update_pricing_config
from app.schemas.schemas import (
    MaintenanceModeRequest, AppShutdownRequest, EmergencyLockRequest,
    GlobalToggleRequest, DisableApiRequest,
    FeatureFlagCreate, FeatureFlagUpdate, FeatureFlagResponse,
    MessageResponse,
)
from app.core.database import get_db

router = APIRouter(prefix="/api/v1/admin/super", tags=["Super Admin"])


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# ── App Lifecycle ─────────────────────────────────────────────────────────────

@router.post("/app/shutdown", response_model=MessageResponse)
async def app_shutdown(body: AppShutdownRequest, request: Request, actor: UserModel = Depends(require_super_admin)):
    """enabled=False shuts down the app; enabled=True re-enables it."""
    await update_system_config({"app_enabled": body.enabled}, str(actor.id))
    action = "app_enable" if body.enabled else "app_shutdown"
    await log_action(str(actor.id), actor.role, action, "system:app_enabled",
                     {"enabled": body.enabled, "reason": body.reason}, _ip(request))
    return {"message": f"Application is now {'online' if body.enabled else 'offline'}.", "detail": body.reason}


@router.post("/maintenance", response_model=MessageResponse)
async def toggle_maintenance(body: MaintenanceModeRequest, request: Request, actor: UserModel = Depends(require_super_admin)):
    await update_system_config({"maintenance_mode": body.enabled}, str(actor.id))
    await log_action(str(actor.id), actor.role, "maintenance_on" if body.enabled else "maintenance_off",
                     "system:maintenance_mode", {"enabled": body.enabled, "reason": body.reason}, _ip(request))
    return {"message": f"Maintenance mode {'activated' if body.enabled else 'deactivated'}.", "detail": body.reason}


@router.post("/emergency-lock", response_model=MessageResponse)
async def emergency_lock(body: EmergencyLockRequest, request: Request, actor: UserModel = Depends(require_super_admin)):
    """Instantly freezes the ENTIRE platform. Use during security incidents."""
    await update_system_config({"emergency_lock": body.locked}, str(actor.id))
    await log_action(str(actor.id), actor.role, "emergency_lock_on" if body.locked else "emergency_lock_off",
                     "system:emergency_lock", {"locked": body.locked, "reason": body.reason}, _ip(request))
    return {"message": f"Emergency lock {'ACTIVATED' if body.locked else 'released'}.", "detail": body.reason}


# ── Global Toggles ────────────────────────────────────────────────────────────

ALLOWED_TOGGLES = {
    "uploads_enabled", "payments_enabled", "delivery_enabled",
    "printing_enabled", "login_register_enabled", "order_creation_enabled",
}

@router.post("/toggle", response_model=MessageResponse)
async def global_toggle(body: GlobalToggleRequest, request: Request, actor: UserModel = Depends(require_super_admin)):
    """Toggle global system switches (uploads, payments, delivery, etc.)."""
    if body.field not in ALLOWED_TOGGLES:
        raise HTTPException(400, f"Unknown field '{body.field}'. Allowed: {sorted(ALLOWED_TOGGLES)}")
    await update_system_config({body.field: body.enabled}, str(actor.id))
    await log_action(str(actor.id), actor.role, "global_toggle", f"system:{body.field}",
                     {"field": body.field, "enabled": body.enabled}, _ip(request))
    label = body.field.replace("_enabled", "").replace("_", " ").title()
    return {"message": f"{label} is now {'enabled' if body.enabled else 'disabled'} globally."}


@router.post("/disable-api", response_model=MessageResponse)
async def disable_api_path(body: DisableApiRequest, request: Request, actor: UserModel = Depends(require_super_admin)):
    """Disable or re-enable a specific API path without restarting the server."""
    conf = await get_system_config()
    updated_map = {**conf.disabled_apis, body.path: body.disabled}
    updated_map = {k: v for k, v in updated_map.items() if v}
    await update_system_config({"disabled_apis": updated_map}, str(actor.id))
    await log_action(str(actor.id), actor.role, "disable_api", f"api:{body.path}",
                     {"path": body.path, "disabled": body.disabled}, _ip(request))
    return {"message": f"API path '{body.path}' is now {'disabled' if body.disabled else 're-enabled'}."}


# ── Global Feature Flags ──────────────────────────────────────────────────────

@router.get("/flags", response_model=list[FeatureFlagResponse])
async def list_global_flags(actor: UserModel = Depends(require_super_admin)):
    flags = await list_flags(scope=FlagScope.GLOBAL)
    return [FeatureFlagResponse(id=str(f.id), feature_name=f.feature_name, enabled=f.enabled,
                                scope=f.scope, shop_id=f.shop_id, description=f.description,
                                updated_by=f.updated_by, updated_at=f.updated_at) for f in flags]


@router.post("/flags", response_model=FeatureFlagResponse)
async def upsert_flag(body: FeatureFlagCreate, request: Request, actor: UserModel = Depends(require_super_admin)):
    if body.scope == FlagScope.SHOP and not body.shop_id:
        raise HTTPException(400, "shop_id required for shop-scoped flags")
    flag = await set_flag(body.feature_name, body.enabled, body.scope, body.shop_id, str(actor.id), body.description)
    await log_action(str(actor.id), actor.role, "set_flag", f"flag:{body.feature_name}", body.dict(), _ip(request))
    return FeatureFlagResponse(id=str(flag.id), feature_name=flag.feature_name, enabled=flag.enabled,
                               scope=flag.scope, shop_id=flag.shop_id, description=flag.description,
                               updated_by=flag.updated_by, updated_at=flag.updated_at)


@router.put("/flags/{feature_name}", response_model=MessageResponse)
async def update_flag(feature_name: str, body: FeatureFlagUpdate, request: Request, actor: UserModel = Depends(require_super_admin)):
    await set_flag(feature_name, body.enabled, FlagScope.GLOBAL, None, str(actor.id), body.description)
    await log_action(str(actor.id), actor.role, "update_flag", f"flag:{feature_name}", body.dict(), _ip(request))
    return {"message": f"Feature '{feature_name}' is now {'enabled' if body.enabled else 'disabled'} globally."}


@router.delete("/flags/{feature_name}", response_model=MessageResponse)
async def remove_flag(feature_name: str, request: Request, actor: UserModel = Depends(require_super_admin)):
    removed = await delete_flag(feature_name, FlagScope.GLOBAL, None, str(actor.id))
    await log_action(str(actor.id), actor.role, "delete_flag", f"flag:{feature_name}", {}, _ip(request))
    if not removed:
        raise HTTPException(404, f"Flag '{feature_name}' not found")
    return {"message": f"Flag '{feature_name}' removed. Defaults to enabled."}


# ── Admin: All Orders ─────────────────────────────────────────────────────────

@router.get("/orders", summary="View all orders across all shops")
async def all_orders(
    status: Optional[str] = Query(None),
    shop_id: Optional[str] = Query(None),
    limit: int = Query(50, le=200),
    skip: int = Query(0),
    actor: UserModel = Depends(require_super_admin),
):
    db = get_db()
    query: dict = {}
    if status:
        query["status"] = status
    if shop_id:
        query["shop_id"] = shop_id
    cursor = db.orders.find(query).sort("created_at", -1).skip(skip).limit(limit)
    docs = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        docs.append(doc)
    total = await db.orders.count_documents(query)
    return {"orders": docs, "total": total}


# ── Admin: Pricing ────────────────────────────────────────────────────────────

@router.put("/pricing/{shop_id}", response_model=MessageResponse)
async def update_shop_pricing(shop_id: str, updates: dict, request: Request, actor: UserModel = Depends(require_super_admin)):
    """Update pricing configuration for any shop."""
    await update_pricing_config(shop_id, updates, str(actor.id))
    await log_action(str(actor.id), actor.role, "update_pricing", f"shop:{shop_id}", updates, _ip(request))
    return {"message": f"Pricing updated for shop '{shop_id}'."}


# ── Admin: Analytics ──────────────────────────────────────────────────────────

@router.get("/analytics", summary="Platform-level analytics")
async def platform_analytics(actor: UserModel = Depends(require_super_admin)):
    db = get_db()
    total_users = await db.users.count_documents({"role": "user"})
    total_orders = await db.orders.count_documents({})
    total_paid = await db.payments.count_documents({"status": "paid"})

    # Revenue
    pipeline = [{"$match": {"status": "paid"}}, {"$group": {"_id": None, "total": {"$sum": "$amount"}}}]
    rev_result = await db.payments.aggregate(pipeline).to_list(1)
    total_revenue = rev_result[0]["total"] if rev_result else 0.0

    # Orders by status
    status_pipeline = [{"$group": {"_id": "$status", "count": {"$sum": 1}}}]
    status_counts = {}
    async for doc in db.orders.aggregate(status_pipeline):
        status_counts[doc["_id"]] = doc["count"]

    return {
        "total_users": total_users,
        "total_orders": total_orders,
        "total_paid_orders": total_paid,
        "total_revenue_inr": round(total_revenue, 2),
        "orders_by_status": status_counts,
    }


# ── Admin: Users ──────────────────────────────────────────────────────────────

@router.get("/users", summary="List all users")
async def list_users(
    role: Optional[str] = Query(None),
    limit: int = Query(50, le=200),
    skip: int = Query(0),
    actor: UserModel = Depends(require_super_admin),
):
    db = get_db()
    query: dict = {}
    if role:
        query["role"] = role
    cursor = db.users.find(query, {"hashed_password": 0, "refresh_tokens": 0}).sort("created_at", -1).skip(skip).limit(limit)
    users = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        users.append(doc)
    return {"users": users, "total": await db.users.count_documents(query)}


@router.patch("/users/{user_id}/disable", response_model=MessageResponse)
async def disable_user(user_id: str, disable: bool = True, actor: UserModel = Depends(require_super_admin)):
    db = get_db()
    from bson import ObjectId
    await db.users.update_one({"_id": ObjectId(user_id)}, {"$set": {"is_active": not disable}})
    return {"message": f"User {'disabled' if disable else 're-enabled'} successfully."}


# ── Status + Audit ────────────────────────────────────────────────────────────

@router.get("/status", summary="Full system status")
async def system_status(actor: UserModel = Depends(require_super_admin)):
    conf = await get_system_config()
    active = await get_active_features()
    return {"system_config": conf.dict(), "active_features": active.dict()}


@router.get("/audit-logs", summary="Audit log")
async def fetch_audit_logs(
    actor_id: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    limit: int = Query(100, le=500),
    skip: int = Query(0),
    actor: UserModel = Depends(require_super_admin),
):
    return await get_audit_logs(actor_id=actor_id, action=action, limit=limit, skip=skip)
