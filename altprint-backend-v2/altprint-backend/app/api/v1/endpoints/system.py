"""
Alt Print – Public System Endpoints
No authentication required. Always available even during maintenance.
Frontend polls these to determine what to show.
"""

from typing import Optional
from fastapi import APIRouter, Query
from app.services.feature_flag_service import get_system_config, get_active_features
from app.schemas.schemas import ActiveFeaturesResponse

router = APIRouter(prefix="/api/v1/system", tags=["System Config"])


@router.get("/config", summary="Raw system config (no auth)")
async def system_config():
    """Returns the global system on/off switches. Frontend uses this for maintenance screen."""
    conf = await get_system_config()
    return {
        "app_enabled": conf.app_enabled,
        "maintenance_mode": conf.maintenance_mode,
        "emergency_lock": conf.emergency_lock,
        "uploads_enabled": conf.uploads_enabled,
        "payments_enabled": conf.payments_enabled,
        "delivery_enabled": conf.delivery_enabled,
        "printing_enabled": conf.printing_enabled,
        "login_register_enabled": conf.login_register_enabled,
        "order_creation_enabled": conf.order_creation_enabled,
    }


@router.get("/active-features", response_model=ActiveFeaturesResponse, summary="Merged feature map for frontend")
async def active_features(shop_id: Optional[str] = Query(None, description="Include shop-level flag overrides")):
    """
    Frontend's single source of truth.
    Call on app start and subscribe to WebSocket for live updates.

    Example:
        GET /api/v1/system/active-features?shop_id=SHOP123

    Response includes app_enabled, maintenance_mode, and a flat features dict.
    Show/hide buttons based on features map values.
    """
    return await get_active_features(shop_id=shop_id)
