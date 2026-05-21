"""
Alt Print – Redis Client
Async Redis with helpers for caching and WebSocket pub/sub fanout.
"""

import json
from typing import Any, Optional
import redis.asyncio as aioredis
from app.config.settings import get_settings

settings = get_settings()

NS_FLAG      = "altprint:flag:"
NS_SYSCONF   = "altprint:sysconf"
NS_SHOPCONF  = "altprint:shopconf:"
PUBSUB_CHANNEL = "altprint:flag_updates"

_redis: aioredis.Redis | None = None


def get_redis() -> aioredis.Redis:
    if _redis is None:
        raise RuntimeError("Redis not initialised – call connect_redis() first.")
    return _redis


async def connect_redis() -> None:
    global _redis
    _redis = await aioredis.from_url(
        settings.REDIS_URL,
        encoding="utf-8",
        decode_responses=True,
    )


async def close_redis() -> None:
    if _redis:
        await _redis.close()


async def cache_set(key: str, value: Any, ttl: int = settings.FLAG_CACHE_TTL) -> None:
    await get_redis().setex(key, ttl, json.dumps(value, default=str))


async def cache_get(key: str) -> Optional[Any]:
    raw = await get_redis().get(key)
    return json.loads(raw) if raw is not None else None


async def cache_delete(key: str) -> None:
    await get_redis().delete(key)


async def publish_flag_update(payload: dict) -> None:
    await get_redis().publish(PUBSUB_CHANNEL, json.dumps(payload, default=str))
