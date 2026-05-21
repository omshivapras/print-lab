"""
Alt Print – MongoDB Document Models
Pydantic schemas for all MongoDB collections.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Optional, Any
from pydantic import BaseModel, Field
from bson import ObjectId


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PyObjectId(ObjectId):
    @classmethod
    def __get_validators__(cls):
        yield cls.validate

    @classmethod
    def validate(cls, v):
        if not ObjectId.is_valid(v):
            raise ValueError("Invalid ObjectId")
        return ObjectId(v)

    @classmethod
    def __modify_schema__(cls, field_schema):
        field_schema.update(type="string")


# ── Enums ─────────────────────────────────────────────────────────────────────

class UserRole(str, Enum):
    USER = "user"
    SHOP_ADMIN = "shop_admin"
    SUPER_ADMIN = "super_admin"


class OrderStatus(str, Enum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    PRINTING = "printing"
    READY = "ready"
    OUT_FOR_DELIVERY = "out_for_delivery"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class DeliveryType(str, Enum):
    PICKUP = "pickup"
    HOME_DELIVERY = "home_delivery"


class PrintType(str, Enum):
    BLACK_WHITE = "black_white"
    COLOR = "color"


class PrintSide(str, Enum):
    SINGLE = "single"
    DOUBLE = "double"


class PaperSize(str, Enum):
    A4 = "A4"
    A3 = "A3"
    LETTER = "Letter"
    LEGAL = "Legal"


class PaymentStatus(str, Enum):
    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"
    REFUNDED = "refunded"


class FlagScope(str, Enum):
    GLOBAL = "global"
    SHOP = "shop"


# ── User ──────────────────────────────────────────────────────────────────────

class UserModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    full_name: str
    email: str
    phone_number: str
    hashed_password: str
    address: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    role: UserRole = UserRole.USER
    shop_id: Optional[str] = None
    is_active: bool = True
    refresh_tokens: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── File (per uploaded document) ──────────────────────────────────────────────

class FileCustomization(BaseModel):
    print_type: PrintType = PrintType.BLACK_WHITE
    copies: int = 1
    print_side: PrintSide = PrintSide.SINGLE
    spiral_binding: bool = False
    colored_sheet: bool = False
    paper_size: PaperSize = PaperSize.A4
    notes: Optional[str] = None


class FileModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    user_id: str
    order_id: Optional[str] = None
    original_filename: str
    encrypted_filename: str      # hashed + encrypted name in S3
    s3_key: str                  # S3 object key
    file_type: str               # pdf / docx / jpg / png
    file_size_bytes: int
    page_count: int = 0
    mime_type: str
    customization: FileCustomization = Field(default_factory=FileCustomization)
    # Pricing snapshot for this file
    file_price: float = 0.0
    # Auto-delete
    delete_after: datetime
    is_deleted: bool = False
    created_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── Order ─────────────────────────────────────────────────────────────────────

class DeliveryInfo(BaseModel):
    delivery_type: DeliveryType = DeliveryType.PICKUP
    address: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    delivery_fee: float = 0.0
    distance_km: float = 0.0
    estimated_time_minutes: Optional[int] = None


class PricingBreakdown(BaseModel):
    subtotal: float = 0.0
    tax: float = 0.0
    delivery_fee: float = 0.0
    total: float = 0.0
    tax_rate: float = 0.18   # 18% GST


class OrderModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    user_id: str
    shop_id: str
    file_ids: list[str] = Field(default_factory=list)
    status: OrderStatus = OrderStatus.UPLOADED
    delivery_info: DeliveryInfo = Field(default_factory=DeliveryInfo)
    pricing: PricingBreakdown = Field(default_factory=PricingBreakdown)
    payment_id: Optional[str] = None
    razorpay_order_id: Optional[str] = None
    special_instructions: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── Payment ───────────────────────────────────────────────────────────────────

class PaymentModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    order_id: str
    user_id: str
    razorpay_order_id: str
    razorpay_payment_id: Optional[str] = None
    razorpay_signature: Optional[str] = None
    amount: float                  # in INR
    currency: str = "INR"
    status: PaymentStatus = PaymentStatus.PENDING
    method: Optional[str] = None   # upi / card / netbanking
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── Pricing Config ────────────────────────────────────────────────────────────

class PricingConfigModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    shop_id: str
    bw_per_page: float = 1.0          # ₹ per page B&W
    color_per_page: float = 5.0       # ₹ per page Color
    double_side_discount: float = 0.1  # 10% discount for double side
    spiral_binding_cost: float = 30.0  # ₹ flat
    colored_sheet_extra: float = 2.0   # ₹ per page extra
    a3_multiplier: float = 2.0         # A3 costs 2x A4
    delivery_base_fee: float = 20.0    # ₹ base delivery
    delivery_per_km: float = 5.0       # ₹ per km beyond 1km
    tax_rate: float = 0.18             # 18% GST
    updated_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── Notification ──────────────────────────────────────────────────────────────

class NotificationModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    user_id: str
    order_id: Optional[str] = None
    title: str
    body: str
    is_read: bool = False
    created_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── Feature Flag ─────────────────────────────────────────────────────────────

SYSTEM_CONFIG_KEY = "global"


class FeatureFlagModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    feature_name: str
    enabled: bool = True
    scope: FlagScope = FlagScope.GLOBAL
    shop_id: Optional[str] = None
    description: Optional[str] = None
    updated_by: Optional[str] = None
    updated_at: datetime = Field(default_factory=utcnow)
    created_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── System Config ─────────────────────────────────────────────────────────────

class SystemConfigModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    config_key: str = SYSTEM_CONFIG_KEY
    app_enabled: bool = True
    maintenance_mode: bool = False
    emergency_lock: bool = False
    uploads_enabled: bool = True
    payments_enabled: bool = True
    delivery_enabled: bool = True
    printing_enabled: bool = True
    login_register_enabled: bool = True
    order_creation_enabled: bool = True
    disabled_apis: dict[str, bool] = Field(default_factory=dict)
    updated_by: Optional[str] = None
    updated_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── Shop Config ───────────────────────────────────────────────────────────────

class ShopConfigModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    shop_id: str
    shop_name: str
    owner_user_id: str
    bw_print_enabled: bool = True
    color_print_enabled: bool = True
    spiral_binding_enabled: bool = True
    delivery_enabled: bool = True
    double_side_enabled: bool = True
    bulk_orders_enabled: bool = True
    enabled_paper_sizes: list[str] = Field(default_factory=lambda: ["A4", "A3", "Letter"])
    enabled_payment_methods: list[str] = Field(default_factory=lambda: ["upi", "card"])
    lat: float = 12.9716
    lng: float = 77.5946
    delivery_radius_km: float = 10.0
    is_active: bool = True
    updated_by: Optional[str] = None
    updated_at: datetime = Field(default_factory=utcnow)
    created_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── Audit Log ─────────────────────────────────────────────────────────────────

class AuditLogModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    actor_id: str
    actor_role: UserRole
    action: str
    target: str
    payload: dict[str, Any] = Field(default_factory=dict)
    ip_address: Optional[str] = None
    timestamp: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}
