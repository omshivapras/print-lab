"""
Alt Print – Database Connection
Async Motor MongoDB client with all collection indexes created on startup.
"""

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING, IndexModel
from app.config.settings import get_settings

settings = get_settings()

_client: AsyncIOMotorClient | None = None
_db: AsyncIOMotorDatabase | None = None


def get_client() -> AsyncIOMotorClient:
    if _client is None:
        raise RuntimeError("Database not initialised – call connect_db() first.")
    return _client


def get_db() -> AsyncIOMotorDatabase:
    if _db is None:
        raise RuntimeError("Database not initialised – call connect_db() first.")
    return _db


async def connect_db() -> None:
    global _client, _db
    _client = AsyncIOMotorClient(settings.MONGODB_URL)
    _db = _client[settings.MONGODB_DB_NAME]
    await _create_indexes()


async def close_db() -> None:
    if _client:
        _client.close()


async def _create_indexes() -> None:
    db = get_db()

    # users
    await db.users.create_indexes([
        IndexModel([("email", ASCENDING)], unique=True, name="uniq_email"),
        IndexModel([("phone_number", ASCENDING)], unique=True, name="uniq_phone"),
        IndexModel([("role", ASCENDING)], name="idx_role"),
    ])

    # files – auto-delete TTL index
    await db.files.create_indexes([
        IndexModel([("user_id", ASCENDING)], name="idx_file_user"),
        IndexModel([("order_id", ASCENDING)], name="idx_file_order"),
        IndexModel([("delete_after", ASCENDING)], expireAfterSeconds=0, name="ttl_delete_after"),
    ])

    # orders
    await db.orders.create_indexes([
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="idx_user_orders"),
        IndexModel([("shop_id", ASCENDING), ("status", ASCENDING)], name="idx_shop_orders"),
        IndexModel([("status", ASCENDING)], name="idx_status"),
        IndexModel([("razorpay_order_id", ASCENDING)], name="idx_rzp_order"),
    ])

    # payments
    await db.payments.create_indexes([
        IndexModel([("order_id", ASCENDING)], name="idx_pay_order"),
        IndexModel([("razorpay_order_id", ASCENDING)], unique=True, name="uniq_rzp_order"),
        IndexModel([("user_id", ASCENDING)], name="idx_pay_user"),
    ])

    # feature_flags
    await db.feature_flags.create_indexes([
        IndexModel(
            [("feature_name", ASCENDING), ("scope", ASCENDING), ("shop_id", ASCENDING)],
            unique=True,
            name="uniq_flag",
        ),
        IndexModel([("scope", ASCENDING)], name="idx_flag_scope"),
        IndexModel([("shop_id", ASCENDING)], name="idx_flag_shop"),
    ])

    # system_config
    await db.system_config.create_indexes([
        IndexModel([("config_key", ASCENDING)], unique=True, name="uniq_config_key"),
    ])

    # shop_configs
    await db.shop_configs.create_indexes([
        IndexModel([("shop_id", ASCENDING)], unique=True, name="uniq_shop_id"),
        IndexModel([("owner_user_id", ASCENDING)], name="idx_shop_owner"),
    ])

    # pricing_configs
    await db.pricing_configs.create_indexes([
        IndexModel([("shop_id", ASCENDING)], unique=True, name="uniq_pricing_shop"),
    ])

    # notifications
    await db.notifications.create_indexes([
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="idx_notif_user"),
        IndexModel([("is_read", ASCENDING)], name="idx_notif_read"),
    ])

    # audit_logs – 90 day TTL
    await db.audit_logs.create_indexes([
        IndexModel([("timestamp", DESCENDING)], name="idx_audit_ts"),
        IndexModel([("actor_id", ASCENDING)], name="idx_audit_actor"),
        IndexModel([("timestamp", ASCENDING)], expireAfterSeconds=7_776_000, name="ttl_audit_90d"),
    ])


async def _create_new_indexes() -> None:
    """Additional indexes for v2 new features."""
    db = get_db()

    # wallets
    await db.wallets.create_indexes([
        IndexModel([("user_id", ASCENDING)], unique=True, name="uniq_wallet_user"),
    ])

    # wallet_transactions
    await db.wallet_transactions.create_indexes([
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="idx_wallet_tx"),
        IndexModel([("order_id", ASCENDING)], name="idx_wallet_order"),
    ])

    # photo_prints
    await db.photo_prints.create_indexes([
        IndexModel([("user_id", ASCENDING)], name="idx_photo_user"),
        IndexModel([("order_id", ASCENDING)], name="idx_photo_order"),
    ])

    # projects
    await db.projects.create_indexes([
        IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)], name="idx_proj_user"),
        IndexModel([("shop_id", ASCENDING), ("status", ASCENDING)], name="idx_proj_shop"),
    ])

    # prepared_projects
    await db.prepared_projects.create_indexes([
        IndexModel([("shop_id", ASCENDING), ("is_active", ASCENDING)], name="idx_prep_shop"),
        IndexModel([("category", ASCENDING)], name="idx_prep_category"),
    ])

    # pickups
    await db.pickups.create_indexes([
        IndexModel([("user_id", ASCENDING)], name="idx_pickup_user"),
        IndexModel([("shop_id", ASCENDING), ("status", ASCENDING)], name="idx_pickup_shop"),
    ])

    # ratings
    await db.ratings.create_indexes([
        IndexModel([("shop_id", ASCENDING), ("is_visible", ASCENDING)], name="idx_rating_shop"),
        IndexModel([("user_id", ASCENDING), ("order_id", ASCENDING)], unique=True, name="uniq_rating"),
    ])

    # shop_ratings
    await db.shop_ratings.create_indexes([
        IndexModel([("shop_id", ASCENDING)], unique=True, name="uniq_shop_rating"),
    ])

    # binding_configs
    await db.binding_configs.create_indexes([
        IndexModel([("shop_id", ASCENDING)], unique=True, name="uniq_binding_shop"),
    ])
