"""
Alt Print – Application Settings
All configuration loaded from environment variables via Pydantic Settings.
"""

from functools import lru_cache
from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    # ── App ──────────────────────────────────────────────────────────
    APP_NAME: str = "Alt Print"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # ── Security ─────────────────────────────────────────────────────
    SECRET_KEY: str = Field(..., env="SECRET_KEY")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    # 32-byte hex string for AES-256
    AES_KEY: str = Field(..., env="AES_KEY")

    # ── MongoDB ───────────────────────────────────────────────────────
    MONGODB_URL: str = Field(..., env="MONGODB_URL")
    MONGODB_DB_NAME: str = Field(default="altprint", env="MONGODB_DB_NAME")

    # ── Redis ─────────────────────────────────────────────────────────
    REDIS_URL: str = Field(default="redis://localhost:6379/0", env="REDIS_URL")
    FLAG_CACHE_TTL: int = 5   # seconds

    # ── Celery ───────────────────────────────────────────────────────
    CELERY_BROKER_URL: str = Field(default="redis://localhost:6379/1", env="CELERY_BROKER_URL")
    CELERY_RESULT_BACKEND: str = Field(default="redis://localhost:6379/2", env="CELERY_RESULT_BACKEND")

    # ── AWS S3 / Cloudflare R2 (S3-compatible) ────────────────────────
    AWS_ACCESS_KEY_ID: str = Field(default="", env="AWS_ACCESS_KEY_ID")
    AWS_SECRET_ACCESS_KEY: str = Field(default="", env="AWS_SECRET_ACCESS_KEY")
    AWS_REGION: str = Field(default="ap-south-1", env="AWS_REGION")
    S3_BUCKET_NAME: str = Field(default="altprint-docs", env="S3_BUCKET_NAME")
    S3_ENDPOINT_URL: str = Field(default="", env="S3_ENDPOINT_URL")  # for Cloudflare R2
    PRESIGNED_URL_EXPIRY: int = 3600  # 1 hour

    # ── Razorpay ─────────────────────────────────────────────────────
    RAZORPAY_KEY_ID: str = Field(default="", env="RAZORPAY_KEY_ID")
    RAZORPAY_KEY_SECRET: str = Field(default="", env="RAZORPAY_KEY_SECRET")
    RAZORPAY_WEBHOOK_SECRET: str = Field(default="", env="RAZORPAY_WEBHOOK_SECRET")

    # ── Geo defaults ──────────────────────────────────────────────────
    DEFAULT_SHOP_LAT: float = Field(default=12.9716, env="DEFAULT_SHOP_LAT")
    DEFAULT_SHOP_LNG: float = Field(default=77.5946, env="DEFAULT_SHOP_LNG")
    DEFAULT_DELIVERY_RADIUS_KM: float = Field(default=10.0, env="DEFAULT_DELIVERY_RADIUS_KM")

    # ── File upload ───────────────────────────────────────────────────
    MAX_FILE_SIZE_MB: int = 50
    ALLOWED_EXTENSIONS: list[str] = ["pdf", "docx", "jpg", "jpeg", "png"]
    FILE_AUTO_DELETE_DAYS: int = 7

    # ── CORS ──────────────────────────────────────────────────────────
    ALLOWED_ORIGINS: list[str] = Field(default=["*"], env="ALLOWED_ORIGINS")

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    return Settings()
