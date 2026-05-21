"""
Alt Print – WebSocket Real-Time Updates
Clients subscribe to receive instant push events for:
- Order status changes (uploaded → processing → printing → ready → delivered)
- Payment success / failure
- Feature flag changes (buttons disappear instantly)
- System config changes (maintenance mode, shutdown)

Uses Redis Pub/Sub for horizontal scaling across multiple server instances.
"""

import asyncio
import json
import logging
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query
from app.core.redis_client import get_redis, PUBSUB_CHANNEL

logger = logging.getLogger(__name__)
router = APIRouter(tags=["WebSocket"])


class ConnectionManager:
    """Manages all live WebSocket connections, indexed by user_id and shop_id."""

    def __init__(self):
        self._user_connections: dict[str, list[WebSocket]] = {}   # user_id → [ws]
        self._shop_connections: dict[str, list[WebSocket]] = {}   # shop_id → [ws]
        self._global_connections: list[WebSocket] = []            # no filter

    def register(self, ws: WebSocket, user_id: str | None, shop_id: str | None) -> None:
        if user_id:
            self._user_connections.setdefault(user_id, []).append(ws)
        if shop_id:
            self._shop_connections.setdefault(shop_id, []).append(ws)
        if not user_id and not shop_id:
            self._global_connections.append(ws)
        logger.info("WS connected user=%s shop=%s", user_id, shop_id)

    def unregister(self, ws: WebSocket, user_id: str | None, shop_id: str | None) -> None:
        if user_id:
            self._user_connections.get(user_id, []).remove(ws) if ws in self._user_connections.get(user_id, []) else None
        if shop_id:
            self._shop_connections.get(shop_id, []).remove(ws) if ws in self._shop_connections.get(shop_id, []) else None
        if ws in self._global_connections:
            self._global_connections.remove(ws)

    async def broadcast_to_user(self, user_id: str, message: dict) -> None:
        """Send event to a specific user's connected devices."""
        data = json.dumps(message, default=str)
        for ws in list(self._user_connections.get(user_id, [])):
            try:
                await ws.send_text(data)
            except Exception:
                pass

    async def broadcast_to_shop(self, shop_id: str, message: dict) -> None:
        """Send event to all devices subscribed to a shop."""
        data = json.dumps(message, default=str)
        for ws in list(self._shop_connections.get(shop_id, [])):
            try:
                await ws.send_text(data)
            except Exception:
                pass

    async def broadcast_all(self, message: dict) -> None:
        """Send event to every connected client."""
        data = json.dumps(message, default=str)
        all_ws = (
            list(self._global_connections)
            + [ws for conns in self._user_connections.values() for ws in conns]
            + [ws for conns in self._shop_connections.values() for ws in conns]
        )
        for ws in all_ws:
            try:
                await ws.send_text(data)
            except Exception:
                pass


manager = ConnectionManager()

_listener_task: asyncio.Task | None = None


async def start_redis_listener() -> None:
    global _listener_task
    _listener_task = asyncio.create_task(_redis_listener())


async def stop_redis_listener() -> None:
    if _listener_task:
        _listener_task.cancel()


async def _redis_listener() -> None:
    """
    Subscribe to Redis Pub/Sub channel.
    Forward every message to the appropriate WebSocket subscribers.
    Runs forever as a background asyncio task.
    """
    r = get_redis()
    pubsub = r.pubsub()
    await pubsub.subscribe(PUBSUB_CHANNEL)
    logger.info("Redis Pub/Sub listener started on %s", PUBSUB_CHANNEL)

    try:
        async for raw in pubsub.listen():
            if raw["type"] != "message":
                continue
            try:
                payload = json.loads(raw["data"])
            except (json.JSONDecodeError, TypeError):
                continue

            event = payload.get("event", "")
            shop_id = payload.get("shop_id")

            if event in ("flag_update", "system_config_update", "flag_deleted"):
                # Platform-wide: broadcast to everyone
                await manager.broadcast_all(payload)

            elif event == "shop_config_update" and shop_id:
                # Shop-specific: only shop subscribers + everyone with no filter
                await manager.broadcast_to_shop(shop_id, payload)

            elif event in ("order_status_update", "payment_success", "payment_failed"):
                user_id = payload.get("user_id")
                if user_id:
                    await manager.broadcast_to_user(user_id, payload)

    except asyncio.CancelledError:
        await pubsub.unsubscribe(PUBSUB_CHANNEL)
        logger.info("Redis listener stopped.")
    except Exception as e:
        logger.error("Redis listener error: %s", e)


# ── WebSocket Endpoint ────────────────────────────────────────────────────────

@router.websocket("/api/v1/ws/updates")
async def websocket_updates(
    ws: WebSocket,
    user_id: str | None = Query(None, description="Subscribe to personal order updates"),
    shop_id: str | None = Query(None, description="Subscribe to shop-level updates"),
):
    """
    Real-time updates WebSocket.

    Connect as a regular user to get order + payment updates:
      wss://api.altprint.in/api/v1/ws/updates?user_id=USER_ID

    Connect as shop to get flag/config updates for your shop:
      wss://api.altprint.in/api/v1/ws/updates?shop_id=SHOP123

    Connect without params to get global system updates only:
      wss://api.altprint.in/api/v1/ws/updates

    Messages sent to client:
    {
      "event": "order_status_update" | "payment_success" | "flag_update" |
               "system_config_update" | "shop_config_update" | "initial_snapshot",
      ...event-specific fields...
    }
    """
    await ws.accept()
    manager.register(ws, user_id, shop_id)

    # Send initial feature snapshot on connect
    try:
        from app.services.feature_flag_service import get_active_features
        snapshot = await get_active_features(shop_id=shop_id)
        await ws.send_text(json.dumps({
            "event": "initial_snapshot",
            "data": snapshot.dict(),
        }, default=str))
    except Exception:
        pass

    try:
        while True:
            try:
                data = await asyncio.wait_for(ws.receive_text(), timeout=30.0)
                if data == "ping":
                    await ws.send_text(json.dumps({"event": "pong"}))
            except asyncio.TimeoutError:
                await ws.send_text(json.dumps({"event": "keepalive"}))
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.warning("WS error: %s", e)
    finally:
        manager.unregister(ws, user_id, shop_id)
