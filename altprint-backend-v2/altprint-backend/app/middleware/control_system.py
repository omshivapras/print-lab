"""
Alt Print – Control System Middleware
Platform-level gate: runs before authentication on every request.
Checks emergency lock → app shutdown → maintenance → disabled APIs → path guards.
"""

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.services.feature_flag_service import get_system_config

_EXEMPT = {
    "/", "/health", "/docs", "/openapi.json", "/redoc",
    "/api/v1/system/config",
    "/api/v1/system/active-features",
    "/api/v1/ws/updates",
}

_PATH_GUARDS: dict[str, str] = {
    "/api/v1/auth/login":    "login_register_enabled",
    "/api/v1/auth/register": "login_register_enabled",
    "/api/v1/files/upload":  "uploads_enabled",
    "/api/v1/payments":      "payments_enabled",
    "/api/v1/orders":        "order_creation_enabled",
    "/api/v1/delivery":      "delivery_enabled",
    "/api/v1/print":         "printing_enabled",
}


class ControlSystemMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path

        if path in _EXEMPT or path.startswith("/api/v1/admin"):
            return await call_next(request)

        try:
            conf = await get_system_config()
        except Exception:
            return await call_next(request)

        if conf.emergency_lock:
            return _error(503, "Emergency lock is active. Platform temporarily unavailable.")

        if not conf.app_enabled:
            return _error(503, "Alt Print is currently offline. Please try again later.")

        if conf.maintenance_mode:
            return _error(503, "Service temporarily unavailable. Maintenance in progress.")

        if conf.disabled_apis.get(path, False):
            return _error(503, f"This API endpoint is temporarily disabled.")

        for prefix, field in _PATH_GUARDS.items():
            if path.startswith(prefix):
                if not getattr(conf, field, True):
                    label = field.replace("_enabled", "").replace("_", " ").title()
                    return _error(503, f"{label} is currently unavailable.")
                break

        return await call_next(request)


def _error(code: int, msg: str) -> JSONResponse:
    return JSONResponse(status_code=code, content={"message": msg, "status_code": code})
