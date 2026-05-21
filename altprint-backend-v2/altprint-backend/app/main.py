"""
Alt Print – FastAPI Application Entry Point
Registers all middleware, routers, startup/shutdown lifecycle hooks.
"""

import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from app.config.settings import get_settings
from app.core.database import connect_db, close_db
from app.core.redis_client import connect_redis, close_redis
from app.middleware.control_system import ControlSystemMiddleware

from app.api.v1.endpoints.auth       import router as auth_router
from app.api.v1.endpoints.files      import router as files_router
from app.api.v1.endpoints.orders     import router as orders_router
from app.api.v1.endpoints.payments   import router as payments_router
from app.api.v1.endpoints.system     import router as system_router
from app.api.v1.endpoints.super_admin import router as super_admin_router
from app.api.v1.endpoints.shop_admin  import router as shop_admin_router
from app.api.v1.endpoints.wallet     import router as wallet_router
from app.api.v1.endpoints.photos     import router as photos_router
from app.api.v1.endpoints.projects   import router as projects_router
from app.api.v1.endpoints.ratings    import router as ratings_router
from app.api.v1.endpoints.extras     import (
    pickup_router, prepared_router, binding_router,
)
from app.api.v1.endpoints.websocket  import (
    router as ws_router,
    start_redis_listener,
    stop_redis_listener,
)

settings = get_settings()

logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s – %(message)s",
)
logger = logging.getLogger(__name__)

# ── Rate limiter ──────────────────────────────────────────────────────────────
limiter = Limiter(key_func=get_remote_address, default_limits=["200/minute"])


# ── Lifespan (startup / shutdown) ─────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("🚀 Starting Alt Print backend …")
    await connect_db()
    from app.core.database import _create_new_indexes
    await _create_new_indexes()
    await connect_redis()
    await start_redis_listener()
    logger.info("✅ Alt Print backend is ready.")
    yield
    logger.info("🛑 Shutting down Alt Print backend …")
    await stop_redis_listener()
    await close_redis()
    await close_db()
    logger.info("✅ Shutdown complete.")


# ── Application ───────────────────────────────────────────────────────────────
app = FastAPI(
    title="Alt Print API",
    version=settings.APP_VERSION,
    description=(
        "Production backend for **Alt Print** – smart xerox/printing service.\n\n"
        "Supports Android & iOS via React Native frontend.\n\n"
        "Features: JWT auth · AES-256 file encryption · S3/R2 storage · "
        "Razorpay UPI payments · Dynamic pricing · Live order tracking · "
        "WebSocket real-time updates · Super Admin & Shop Admin control system."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# ── Middleware (applied bottom-up, so top runs first) ─────────────────────────

# 1. CORS – allow React Native app on any origin in dev; restrict in prod
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)

# 2. Control-system gate (maintenance, shutdown, disabled APIs)
#    Runs BEFORE auth – blocks everyone including admins during emergency lock
app.add_middleware(ControlSystemMiddleware)

# 3. Rate limiting
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


# ── Global exception handler ──────────────────────────────────────────────────
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled exception on %s: %s", request.url.path, exc, exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"message": "Internal server error. Please try again later."},
    )


# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(system_router)        # public  – no auth
app.include_router(ws_router)            # WebSocket – no auth
app.include_router(auth_router)          # auth    – register/login
app.include_router(files_router)         # files   – upload/manage
app.include_router(orders_router)        # orders  – create/track
app.include_router(payments_router)      # payments – Razorpay
app.include_router(super_admin_router)   # super admin control
app.include_router(shop_admin_router)    # shop admin control


# ── Health & root ─────────────────────────────────────────────────────────────
@app.get("/health", tags=["Health"], summary="Liveness probe for Docker/K8s")
async def health():
    return {"status": "ok", "version": settings.APP_VERSION, "app": settings.APP_NAME}


@app.get("/", tags=["Health"])
async def root():
    return {
        "message": "Alt Print API",
        "version": settings.APP_VERSION,
        "docs": "/docs",
        "health": "/health",
    }
