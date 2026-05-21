"""
Alt Print – Shop Admin Control API
Shop-level control. Shop admins can only manage their OWN shop.
Super admins can manage any shop.
"""

from fastapi import APIRouter, Depends, Request, HTTPException, Path, Query
from app.middleware.auth import require_shop_admin, require_shop_ownership, get_current_user
from app.models.models import UserModel, FlagScope
from app.services.feature_flag_service import (
    get_shop_config, update_shop_config, get_flag,
    set_flag, list_flags, delete_flag,
)
from app.services.audit_service import log_action
from app.services.pricing_service import update_pricing_config, get_pricing_config
from app.schemas.schemas import (
    ShopConfigUpdate, ShopConfigResponse, MessageResponse,
    FeatureFlagCreate, FeatureFlagUpdate, FeatureFlagResponse,
)
from app.core.database import get_db

router = APIRouter(prefix="/api/v1/admin/shop", tags=["Shop Admin"])


def _ip(r: Request) -> str:
    return r.client.host if r.client else "unknown"


def _to_shop_resp(conf) -> ShopConfigResponse:
    return ShopConfigResponse(
        shop_id=conf.shop_id, shop_name=conf.shop_name,
        bw_print_enabled=conf.bw_print_enabled, color_print_enabled=conf.color_print_enabled,
        spiral_binding_enabled=conf.spiral_binding_enabled, delivery_enabled=conf.delivery_enabled,
        double_side_enabled=conf.double_side_enabled, bulk_orders_enabled=conf.bulk_orders_enabled,
        enabled_paper_sizes=conf.enabled_paper_sizes, enabled_payment_methods=conf.enabled_payment_methods,
        delivery_radius_km=conf.delivery_radius_km, is_active=conf.is_active,
        updated_at=conf.updated_at,
    )


@router.get("/{shop_id}/config", response_model=ShopConfigResponse)
async def get_config(shop_id: str = Path(...), actor: UserModel = Depends(require_shop_admin)):
    await require_shop_ownership(shop_id, actor)
    conf = await get_shop_config(shop_id)
    if not conf:
        raise HTTPException(404, f"Shop '{shop_id}' not found")
    return _to_shop_resp(conf)


@router.patch("/{shop_id}/config", response_model=ShopConfigResponse)
async def update_config(
    body: ShopConfigUpdate, shop_id: str = Path(...),
    request: Request = None, actor: UserModel = Depends(require_shop_admin),
):
    """Update shop-level service toggles. Instantly affects frontend via WebSocket."""
    await require_shop_ownership(shop_id, actor)
    updated = await update_shop_config(shop_id, body, str(actor.id))
    await log_action(str(actor.id), actor.role, "shop_config_update", f"shop:{shop_id}",
                     body.dict(exclude_none=True), _ip(request))
    return _to_shop_resp(updated)


@router.get("/{shop_id}/flags", response_model=list[FeatureFlagResponse])
async def list_shop_flags(shop_id: str = Path(...), actor: UserModel = Depends(require_shop_admin)):
    await require_shop_ownership(shop_id, actor)
    flags = await list_flags(scope=FlagScope.SHOP, shop_id=shop_id)
    return [FeatureFlagResponse(id=str(f.id), feature_name=f.feature_name, enabled=f.enabled,
                                scope=f.scope, shop_id=f.shop_id, description=f.description,
                                updated_by=f.updated_by, updated_at=f.updated_at) for f in flags]


@router.post("/{shop_id}/flags", response_model=FeatureFlagResponse)
async def set_shop_flag(
    body: FeatureFlagCreate, shop_id: str = Path(...),
    request: Request = None, actor: UserModel = Depends(require_shop_admin),
):
    """Set a shop-scoped feature flag. Shops cannot enable globally disabled features."""
    await require_shop_ownership(shop_id, actor)

    global_state = await get_flag(body.feature_name, FlagScope.GLOBAL)
    if not global_state and body.enabled:
        raise HTTPException(403, f"Feature '{body.feature_name}' is globally disabled. Shop cannot override.")

    flag = await set_flag(body.feature_name, body.enabled, FlagScope.SHOP, shop_id, str(actor.id), body.description)
    await log_action(str(actor.id), actor.role, "set_shop_flag", f"shop:{shop_id}:flag:{body.feature_name}",
                     body.dict(), _ip(request))
    return FeatureFlagResponse(id=str(flag.id), feature_name=flag.feature_name, enabled=flag.enabled,
                               scope=flag.scope, shop_id=flag.shop_id, description=flag.description,
                               updated_by=flag.updated_by, updated_at=flag.updated_at)


@router.put("/{shop_id}/flags/{feature_name}", response_model=MessageResponse)
async def toggle_shop_flag(
    body: FeatureFlagUpdate, shop_id: str = Path(...), feature_name: str = Path(...),
    request: Request = None, actor: UserModel = Depends(require_shop_admin),
):
    await require_shop_ownership(shop_id, actor)
    global_state = await get_flag(feature_name, FlagScope.GLOBAL)
    if not global_state and body.enabled:
        raise HTTPException(403, f"Feature '{feature_name}' is globally disabled.")
    await set_flag(feature_name, body.enabled, FlagScope.SHOP, shop_id, str(actor.id), body.description)
    await log_action(str(actor.id), actor.role, "toggle_shop_flag", f"shop:{shop_id}:flag:{feature_name}",
                     body.dict(), _ip(request))
    return {"message": f"Feature '{feature_name}' is now {'enabled' if body.enabled else 'disabled'} for shop '{shop_id}'."}


@router.delete("/{shop_id}/flags/{feature_name}", response_model=MessageResponse)
async def remove_shop_flag(
    shop_id: str = Path(...), feature_name: str = Path(...),
    request: Request = None, actor: UserModel = Depends(require_shop_admin),
):
    await require_shop_ownership(shop_id, actor)
    removed = await delete_flag(feature_name, FlagScope.SHOP, shop_id, str(actor.id))
    await log_action(str(actor.id), actor.role, "delete_shop_flag", f"shop:{shop_id}:flag:{feature_name}", {}, _ip(request))
    if not removed:
        raise HTTPException(404, f"Flag '{feature_name}' not found for shop '{shop_id}'")
    return {"message": f"Flag '{feature_name}' removed. Reverts to global setting."}


# ── Quick Toggles ─────────────────────────────────────────────────────────────

@router.post("/{shop_id}/quick/disable-bw", response_model=MessageResponse)
async def quick_disable_bw(shop_id: str = Path(...), request: Request = None, actor: UserModel = Depends(require_shop_admin)):
    await require_shop_ownership(shop_id, actor)
    await update_shop_config(shop_id, ShopConfigUpdate(bw_print_enabled=False), str(actor.id))
    await log_action(str(actor.id), actor.role, "quick_disable_bw", f"shop:{shop_id}", {}, _ip(request))
    return {"message": "Black & white printing disabled for this shop."}


@router.post("/{shop_id}/quick/disable-color", response_model=MessageResponse)
async def quick_disable_color(shop_id: str = Path(...), request: Request = None, actor: UserModel = Depends(require_shop_admin)):
    await require_shop_ownership(shop_id, actor)
    await update_shop_config(shop_id, ShopConfigUpdate(color_print_enabled=False), str(actor.id))
    await log_action(str(actor.id), actor.role, "quick_disable_color", f"shop:{shop_id}", {}, _ip(request))
    return {"message": "Color printing disabled for this shop."}


@router.post("/{shop_id}/quick/disable-delivery", response_model=MessageResponse)
async def quick_disable_delivery(shop_id: str = Path(...), request: Request = None, actor: UserModel = Depends(require_shop_admin)):
    await require_shop_ownership(shop_id, actor)
    await update_shop_config(shop_id, ShopConfigUpdate(delivery_enabled=False), str(actor.id))
    await log_action(str(actor.id), actor.role, "quick_disable_delivery", f"shop:{shop_id}", {}, _ip(request))
    return {"message": "Delivery disabled for this shop."}


@router.post("/{shop_id}/activate", response_model=MessageResponse)
async def toggle_shop_active(
    shop_id: str = Path(...), active: bool = Query(...),
    request: Request = None, actor: UserModel = Depends(require_shop_admin),
):
    await require_shop_ownership(shop_id, actor)
    db = get_db()
    await db.shop_configs.update_one({"shop_id": shop_id}, {"$set": {"is_active": active}})
    await log_action(str(actor.id), actor.role, "shop_activate" if active else "shop_deactivate",
                     f"shop:{shop_id}", {"active": active}, _ip(request))
    return {"message": f"Shop '{shop_id}' is now {'active' if active else 'inactive'}."}


@router.get("/{shop_id}/orders", summary="Shop order list")
async def shop_orders(
    shop_id: str = Path(...),
    status: str = Query(None),
    limit: int = Query(20, le=100),
    skip: int = Query(0),
    actor: UserModel = Depends(require_shop_admin),
):
    await require_shop_ownership(shop_id, actor)
    db = get_db()
    query: dict = {"shop_id": shop_id}
    if status:
        query["status"] = status
    cursor = db.orders.find(query).sort("created_at", -1).skip(skip).limit(limit)
    docs = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        docs.append(doc)
    return {"orders": docs, "total": await db.orders.count_documents(query)}


@router.get("/{shop_id}/pricing", summary="Get shop pricing config")
async def get_pricing(shop_id: str = Path(...), actor: UserModel = Depends(require_shop_admin)):
    await require_shop_ownership(shop_id, actor)
    config = await get_pricing_config(shop_id)
    return config.dict()


@router.put("/{shop_id}/pricing", response_model=MessageResponse)
async def update_pricing(
    shop_id: str = Path(...), updates: dict = None,
    request: Request = None, actor: UserModel = Depends(require_shop_admin),
):
    """Shop admin updates their own pricing (per-page rates, binding cost, etc.)."""
    await require_shop_ownership(shop_id, actor)
    await update_pricing_config(shop_id, updates or {}, str(actor.id))
    await log_action(str(actor.id), actor.role, "update_pricing", f"shop:{shop_id}", updates or {}, _ip(request))
    return {"message": f"Pricing updated for shop '{shop_id}'."}
