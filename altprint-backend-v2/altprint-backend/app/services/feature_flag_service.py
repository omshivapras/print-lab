"""
Alt Print – Feature Flag Service
The control system core. Reads from Redis (5s TTL) → MongoDB.
Broadcasts changes via Redis Pub/Sub for real-time WebSocket push.
"""

from datetime import datetime, timezone
from typing import Optional
from fastapi import HTTPException

from app.core.database import get_db
from app.core.redis_client import (
    cache_get, cache_set, cache_delete,
    publish_flag_update, NS_FLAG, NS_SYSCONF, NS_SHOPCONF,
)
from app.models.models import (
    FeatureFlagModel, SystemConfigModel, ShopConfigModel,
    FlagScope, SYSTEM_CONFIG_KEY, utcnow,
)
from app.schemas.schemas import (
    ActiveFeaturesResponse, ShopConfigResponse, ShopConfigUpdate,
)
from app.config.settings import get_settings

settings = get_settings()

GLOBAL_FEATURES = [
    "black_white_print", "color_print", "spiral_binding", "delivery",
    "double_side_print", "bulk_orders", "uploads", "payments",
    "printing", "login_register", "order_creation",
]


def _flag_key(feature_name: str, scope: FlagScope, shop_id: Optional[str]) -> str:
    return f"{NS_FLAG}{scope}:{shop_id or 'global'}:{feature_name}"


def _shop_key(shop_id: str) -> str:
    return f"{NS_SHOPCONF}{shop_id}"


# ── System Config ─────────────────────────────────────────────────────────────

async def get_system_config() -> SystemConfigModel:
    cached = await cache_get(NS_SYSCONF)
    if cached:
        return SystemConfigModel(**cached)

    db = get_db()
    doc = await db.system_config.find_one({"config_key": SYSTEM_CONFIG_KEY})
    if not doc:
        conf = SystemConfigModel()
        await db.system_config.insert_one(conf.dict(by_alias=True, exclude_none=True))
        doc = conf.dict()

    conf = SystemConfigModel(**doc)
    await cache_set(NS_SYSCONF, conf.dict(), ttl=settings.FLAG_CACHE_TTL)
    return conf


async def update_system_config(updates: dict, actor_id: str) -> SystemConfigModel:
    db = get_db()
    updates["updated_by"] = actor_id
    updates["updated_at"] = utcnow().isoformat()

    await db.system_config.update_one(
        {"config_key": SYSTEM_CONFIG_KEY},
        {"$set": updates},
        upsert=True,
    )
    await cache_delete(NS_SYSCONF)

    conf = await get_system_config()
    await publish_flag_update({"event": "system_config_update", "payload": updates, "actor_id": actor_id})
    return conf


# ── Feature Flags ─────────────────────────────────────────────────────────────

async def get_flag(feature_name: str, scope: FlagScope = FlagScope.GLOBAL, shop_id: Optional[str] = None) -> bool:
    key = _flag_key(feature_name, scope, shop_id)
    cached = await cache_get(key)
    if cached is not None:
        return cached["enabled"]

    db = get_db()
    query: dict = {"feature_name": feature_name, "scope": scope}
    if scope == FlagScope.SHOP:
        query["shop_id"] = shop_id

    doc = await db.feature_flags.find_one(query)
    if doc is None:
        return True  # default: enabled

    flag = FeatureFlagModel(**doc)
    await cache_set(key, {"enabled": flag.enabled}, ttl=settings.FLAG_CACHE_TTL)
    return flag.enabled


async def set_flag(
    feature_name: str, enabled: bool, scope: FlagScope,
    shop_id: Optional[str], actor_id: str, description: Optional[str] = None,
) -> FeatureFlagModel:
    db = get_db()
    now = utcnow()
    payload = {"enabled": enabled, "updated_by": actor_id, "updated_at": now}
    if description is not None:
        payload["description"] = description

    query: dict = {"feature_name": feature_name, "scope": scope}
    if scope == FlagScope.SHOP:
        query["shop_id"] = shop_id

    await db.feature_flags.update_one(
        query,
        {"$set": payload, "$setOnInsert": {"created_at": now, "shop_id": shop_id}},
        upsert=True,
    )
    await cache_delete(_flag_key(feature_name, scope, shop_id))

    doc = await db.feature_flags.find_one(query)
    flag = FeatureFlagModel(**doc)

    await publish_flag_update({
        "event": "flag_update",
        "feature_name": feature_name,
        "enabled": enabled,
        "scope": scope,
        "shop_id": shop_id,
        "actor_id": actor_id,
    })
    return flag


async def list_flags(scope: Optional[FlagScope] = None, shop_id: Optional[str] = None) -> list[FeatureFlagModel]:
    db = get_db()
    query: dict = {}
    if scope:
        query["scope"] = scope
    if shop_id:
        query["shop_id"] = shop_id
    cursor = db.feature_flags.find(query)
    return [FeatureFlagModel(**doc) async for doc in cursor]


async def delete_flag(feature_name: str, scope: FlagScope, shop_id: Optional[str], actor_id: str) -> bool:
    db = get_db()
    query: dict = {"feature_name": feature_name, "scope": scope}
    if scope == FlagScope.SHOP:
        query["shop_id"] = shop_id
    result = await db.feature_flags.delete_one(query)
    if result.deleted_count:
        await cache_delete(_flag_key(feature_name, scope, shop_id))
        await publish_flag_update({"event": "flag_deleted", "feature_name": feature_name,
                                   "scope": scope, "shop_id": shop_id, "actor_id": actor_id})
    return result.deleted_count > 0


# ── Shop Config ───────────────────────────────────────────────────────────────

async def get_shop_config(shop_id: str) -> Optional[ShopConfigModel]:
    cached = await cache_get(_shop_key(shop_id))
    if cached:
        return ShopConfigModel(**cached)

    db = get_db()
    doc = await db.shop_configs.find_one({"shop_id": shop_id})
    if not doc:
        return None

    conf = ShopConfigModel(**doc)
    await cache_set(_shop_key(shop_id), conf.dict(), ttl=30)
    return conf


async def update_shop_config(shop_id: str, updates: ShopConfigUpdate, actor_id: str) -> ShopConfigModel:
    db = get_db()
    conf = await get_shop_config(shop_id)
    if not conf:
        raise HTTPException(status_code=404, detail=f"Shop '{shop_id}' not found")

    patch = updates.dict(exclude_none=True)
    patch["updated_by"] = actor_id
    patch["updated_at"] = utcnow()

    await db.shop_configs.update_one({"shop_id": shop_id}, {"$set": patch})
    await cache_delete(_shop_key(shop_id))

    updated = await get_shop_config(shop_id)
    await publish_flag_update({"event": "shop_config_update", "shop_id": shop_id,
                               "payload": patch, "actor_id": actor_id})
    return updated


# ── Active Features (frontend response) ──────────────────────────────────────

async def get_active_features(shop_id: Optional[str] = None) -> ActiveFeaturesResponse:
    conf = await get_system_config()

    features: dict[str, bool] = {
        "uploads": conf.uploads_enabled,
        "payments": conf.payments_enabled,
        "delivery": conf.delivery_enabled,
        "printing": conf.printing_enabled,
        "login_register": conf.login_register_enabled,
        "order_creation": conf.order_creation_enabled,
    }

    for name in GLOBAL_FEATURES:
        if name not in features:
            features[name] = await get_flag(name, FlagScope.GLOBAL)

    shop_resp: Optional[ShopConfigResponse] = None

    if shop_id:
        shop_conf = await get_shop_config(shop_id)
        if shop_conf:
            features["black_white_print"] = features.get("black_white_print", True) and shop_conf.bw_print_enabled
            features["color_print"] = features.get("color_print", True) and shop_conf.color_print_enabled
            features["spiral_binding"] = features.get("spiral_binding", True) and shop_conf.spiral_binding_enabled
            features["delivery"] = features["delivery"] and shop_conf.delivery_enabled
            features["double_side_print"] = features.get("double_side_print", True) and shop_conf.double_side_enabled
            features["bulk_orders"] = features.get("bulk_orders", True) and shop_conf.bulk_orders_enabled

            db_flags = await list_flags(scope=FlagScope.SHOP, shop_id=shop_id)
            for f in db_flags:
                features[f.feature_name] = f.enabled and features.get(f.feature_name, True)

            shop_resp = ShopConfigResponse(
                shop_id=shop_conf.shop_id, shop_name=shop_conf.shop_name,
                bw_print_enabled=shop_conf.bw_print_enabled, color_print_enabled=shop_conf.color_print_enabled,
                spiral_binding_enabled=shop_conf.spiral_binding_enabled, delivery_enabled=shop_conf.delivery_enabled,
                double_side_enabled=shop_conf.double_side_enabled, bulk_orders_enabled=shop_conf.bulk_orders_enabled,
                enabled_paper_sizes=shop_conf.enabled_paper_sizes,
                enabled_payment_methods=shop_conf.enabled_payment_methods,
                delivery_radius_km=shop_conf.delivery_radius_km, is_active=shop_conf.is_active,
                updated_at=shop_conf.updated_at,
            )

    if conf.emergency_lock or not conf.app_enabled:
        features = {k: False for k in features}

    return ActiveFeaturesResponse(
        app_enabled=conf.app_enabled,
        maintenance_mode=conf.maintenance_mode,
        emergency_lock=conf.emergency_lock,
        features=features,
        shop=shop_resp,
        fetched_at=utcnow(),
    )
