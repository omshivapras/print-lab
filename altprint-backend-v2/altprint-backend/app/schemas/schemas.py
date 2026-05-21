"""
Alt Print – API Schemas
All request/response Pydantic models for every endpoint.
"""

from datetime import datetime
from typing import Optional, Any
from pydantic import BaseModel, Field, EmailStr
from app.models.models import (
    UserRole, OrderStatus, DeliveryType, PrintType,
    PrintSide, PaperSize, PaymentStatus, FlagScope,
    FileCustomization, DeliveryInfo, PricingBreakdown,
)


# ── Auth ──────────────────────────────────────────────────────────────────────

class UserRegisterRequest(BaseModel):
    full_name: str
    email: str
    phone_number: str
    password: str
    address: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None

    class Config:
        json_schema_extra = {
            "example": {
                "full_name": "Ravi Kumar",
                "email": "ravi@example.com",
                "phone_number": "+919876543210",
                "password": "SecurePass@123",
                "address": "123 MG Road, Bengaluru",
                "latitude": 12.9716,
                "longitude": 77.5946
            }
        }


class UserLoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    role: UserRole
    user_id: str


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class UserProfileResponse(BaseModel):
    id: str
    full_name: str
    email: str
    phone_number: str
    address: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]
    role: UserRole
    shop_id: Optional[str]
    created_at: datetime


# ── File Upload ───────────────────────────────────────────────────────────────

class FileCustomizationRequest(BaseModel):
    print_type: PrintType = PrintType.BLACK_WHITE
    copies: int = Field(default=1, ge=1, le=1000)
    print_side: PrintSide = PrintSide.SINGLE
    spiral_binding: bool = False
    colored_sheet: bool = False
    paper_size: PaperSize = PaperSize.A4
    notes: Optional[str] = None


class FileUploadResponse(BaseModel):
    file_id: str
    original_filename: str
    file_type: str
    file_size_bytes: int
    page_count: int
    customization: FileCustomizationRequest
    file_price: float
    delete_after: datetime
    message: str


class FileMetadataResponse(BaseModel):
    file_id: str
    original_filename: str
    file_type: str
    file_size_bytes: int
    page_count: int
    customization: FileCustomizationRequest
    file_price: float
    created_at: datetime


# ── Pricing ───────────────────────────────────────────────────────────────────

class PriceCalculateRequest(BaseModel):
    shop_id: str
    files: list[FileCustomizationRequest]
    page_counts: list[int]
    delivery_type: DeliveryType = DeliveryType.PICKUP
    delivery_distance_km: float = 0.0


class FilePriceDetail(BaseModel):
    file_index: int
    page_count: int
    print_type: str
    copies: int
    base_price: float
    extras: float
    file_total: float


class PriceCalculateResponse(BaseModel):
    file_details: list[FilePriceDetail]
    subtotal: float
    tax: float
    delivery_fee: float
    total: float
    tax_rate: float


# ── Orders ────────────────────────────────────────────────────────────────────

class CreateOrderRequest(BaseModel):
    shop_id: str
    file_ids: list[str]
    delivery_type: DeliveryType = DeliveryType.PICKUP
    delivery_address: Optional[str] = None
    delivery_latitude: Optional[float] = None
    delivery_longitude: Optional[float] = None
    special_instructions: Optional[str] = None

    class Config:
        json_schema_extra = {
            "example": {
                "shop_id": "SHOP123",
                "file_ids": ["file_id_1", "file_id_2"],
                "delivery_type": "home_delivery",
                "delivery_address": "456 Brigade Road, Bengaluru",
                "delivery_latitude": 12.9730,
                "delivery_longitude": 77.6075,
                "special_instructions": "Please call before delivery"
            }
        }


class OrderStatusResponse(BaseModel):
    order_id: str
    status: OrderStatus
    delivery_info: DeliveryInfo
    pricing: PricingBreakdown
    payment_status: Optional[PaymentStatus]
    created_at: datetime
    updated_at: datetime


class OrderListResponse(BaseModel):
    orders: list[OrderStatusResponse]
    total: int
    page: int
    limit: int


class UpdateOrderStatusRequest(BaseModel):
    status: OrderStatus
    note: Optional[str] = None


# ── Payment ───────────────────────────────────────────────────────────────────

class CreatePaymentRequest(BaseModel):
    order_id: str

    class Config:
        json_schema_extra = {"example": {"order_id": "order_id_here"}}


class CreatePaymentResponse(BaseModel):
    razorpay_order_id: str
    razorpay_key_id: str
    amount: int   # in paise
    currency: str
    order_id: str


class VerifyPaymentRequest(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str
    order_id: str


class PaymentResponse(BaseModel):
    payment_id: str
    order_id: str
    status: PaymentStatus
    amount: float
    method: Optional[str]
    created_at: datetime


# ── Feature Flags & Control ───────────────────────────────────────────────────

class FeatureFlagCreate(BaseModel):
    feature_name: str
    enabled: bool = True
    scope: FlagScope = FlagScope.GLOBAL
    shop_id: Optional[str] = None
    description: Optional[str] = None


class FeatureFlagUpdate(BaseModel):
    enabled: bool
    description: Optional[str] = None


class FeatureFlagResponse(BaseModel):
    id: str
    feature_name: str
    enabled: bool
    scope: FlagScope
    shop_id: Optional[str]
    description: Optional[str]
    updated_by: Optional[str]
    updated_at: datetime


class MaintenanceModeRequest(BaseModel):
    enabled: bool
    reason: Optional[str] = None


class AppShutdownRequest(BaseModel):
    enabled: bool
    reason: Optional[str] = None


class EmergencyLockRequest(BaseModel):
    locked: bool
    reason: Optional[str] = None


class GlobalToggleRequest(BaseModel):
    field: str
    enabled: bool


class DisableApiRequest(BaseModel):
    path: str
    disabled: bool


class ShopConfigUpdate(BaseModel):
    bw_print_enabled: Optional[bool] = None
    color_print_enabled: Optional[bool] = None
    spiral_binding_enabled: Optional[bool] = None
    delivery_enabled: Optional[bool] = None
    double_side_enabled: Optional[bool] = None
    bulk_orders_enabled: Optional[bool] = None
    enabled_paper_sizes: Optional[list[str]] = None
    enabled_payment_methods: Optional[list[str]] = None
    delivery_radius_km: Optional[float] = None


class ShopConfigResponse(BaseModel):
    shop_id: str
    shop_name: str
    bw_print_enabled: bool
    color_print_enabled: bool
    spiral_binding_enabled: bool
    delivery_enabled: bool
    double_side_enabled: bool
    bulk_orders_enabled: bool
    enabled_paper_sizes: list[str]
    enabled_payment_methods: list[str]
    delivery_radius_km: float
    is_active: bool
    updated_at: Optional[datetime]


class ActiveFeaturesResponse(BaseModel):
    app_enabled: bool
    maintenance_mode: bool
    emergency_lock: bool
    features: dict[str, bool]
    shop: Optional[ShopConfigResponse]
    fetched_at: datetime


# ── Generic ───────────────────────────────────────────────────────────────────

class MessageResponse(BaseModel):
    message: str
    detail: Optional[Any] = None
