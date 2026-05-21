"""
Alt Print – New Feature Models (v2)
Adds: Wallet, Photo Print, Project Verification,
Pre-Prepared Projects, Physical Pickup, Rating System,
Binding Types upgrade
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Optional, Any
from pydantic import BaseModel, Field
from bson import ObjectId
from app.models.models import PyObjectId, utcnow


# ── NEW Enums ─────────────────────────────────────────────────────────────────

class BindingType(str, Enum):
    NONE          = "none"
    SPIRAL        = "spiral"
    STAPLE        = "staple"
    HARD_COVER    = "hard_cover"
    SOFT_COVER    = "soft_cover"
    PERFECT_BOUND = "perfect_bound"


class PhotoSize(str, Enum):
    SIZE_4X6    = "4x6"
    SIZE_A4     = "A4"
    CUSTOM      = "custom"


class PhotoFinish(str, Enum):
    GLOSSY  = "glossy"
    MATTE   = "matte"


class ProjectStatus(str, Enum):
    UPLOADED    = "uploaded"
    VERIFYING   = "verifying"       # shop is reviewing
    VERIFIED    = "verified"        # shop approved
    REJECTED    = "rejected"        # shop rejected → refund wallet
    PRINTING    = "printing"
    READY       = "ready"
    DELIVERED   = "delivered"
    CANCELLED   = "cancelled"


class WalletTxType(str, Enum):
    CREDIT  = "credit"   # money added (refund, cashback)
    DEBIT   = "debit"    # money used for payment


class PickupStatus(str, Enum):
    REQUESTED   = "requested"
    ASSIGNED    = "assigned"
    PICKED_UP   = "picked_up"
    DELIVERED   = "delivered"
    CANCELLED   = "cancelled"


class PrintCategory(str, Enum):
    DOCUMENT        = "document"        # normal upload + print
    PHOTO           = "photo"           # photo print
    PROJECT         = "project"         # project with verification
    PRE_PREPARED    = "pre_prepared"    # shop template
    PHYSICAL_PICKUP = "physical_pickup" # user hands doc physically


# ── Wallet ────────────────────────────────────────────────────────────────────
# Collection: wallets

class WalletModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    user_id: str
    balance: float = 0.0            # current balance in ₹
    total_credited: float = 0.0
    total_debited: float = 0.0
    updated_at: datetime = Field(default_factory=utcnow)
    created_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# Collection: wallet_transactions

class WalletTransactionModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    user_id: str
    type: WalletTxType
    amount: float
    balance_after: float            # wallet balance after this tx
    description: str                # "Refund for order #123", "Payment for order #456"
    order_id: Optional[str] = None
    reference_id: Optional[str] = None   # razorpay payment id etc
    created_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── Photo Print ───────────────────────────────────────────────────────────────
# Collection: photo_prints

class PhotoPrintModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    user_id: str
    order_id: Optional[str] = None
    storage_path: str               # Firebase / S3 path
    original_filename: str
    photo_size: PhotoSize = PhotoSize.SIZE_4X6
    finish: PhotoFinish = PhotoFinish.glossy
    copies: int = 1
    custom_width_cm: Optional[float] = None    # for custom size
    custom_height_cm: Optional[float] = None
    price: float = 0.0
    shop_id: str
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── Project (with verification) ───────────────────────────────────────────────
# Collection: projects

class ProjectModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    user_id: str
    shop_id: str
    order_id: Optional[str] = None
    title: str
    file_ids: list[str] = Field(default_factory=list)   # uploaded files
    status: ProjectStatus = ProjectStatus.UPLOADED
    binding_type: BindingType = BindingType.SPIRAL
    # Verification
    verification_note: Optional[str] = None             # shop's note to user
    verified_by: Optional[str] = None                   # shop admin user_id
    verified_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None
    # Pricing
    estimated_price: float = 0.0
    final_price: float = 0.0
    # Wallet refund tracking
    refund_issued: bool = False
    refund_amount: float = 0.0
    # Extra
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── Pre-Prepared Project (shop template) ─────────────────────────────────────
# Collection: prepared_projects
# Shop uploads ready-made templates that users can browse and order

class PreparedProjectModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    shop_id: str
    created_by: str                 # shop admin user_id
    title: str
    description: Optional[str] = None
    category: str                   # "assignment", "resume", "poster", etc.
    # Files
    preview_image_path: str         # thumbnail shown to user
    file_path: str                  # actual printable file (protected)
    # Pricing
    base_price: float
    binding_options: list[BindingType] = Field(default_factory=list)
    # Settings
    is_editable: bool = True        # can user edit before printing
    screenshot_protected: bool = True   # no screenshots allowed
    is_active: bool = True
    total_orders: int = 0           # how many times ordered
    # Metadata
    page_count: int = 0
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── Physical Pickup ───────────────────────────────────────────────────────────
# Collection: pickups
# User has a physical document, requests shop to pick it up

class PickupModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    user_id: str
    shop_id: str
    order_id: Optional[str] = None
    status: PickupStatus = PickupStatus.REQUESTED
    # Pickup location
    pickup_address: str
    pickup_latitude: float
    pickup_longitude: float
    # Document details
    document_description: str       # "3 assignment papers", "Land document"
    estimated_pages: int = 0
    # Binding
    binding_type: BindingType = BindingType.NONE
    # Schedule
    preferred_pickup_time: Optional[datetime] = None
    actual_pickup_time: Optional[datetime] = None
    # Pricing
    pickup_fee: float = 0.0
    print_price: float = 0.0
    total_price: float = 0.0
    # Notes
    notes: Optional[str] = None
    assigned_to: Optional[str] = None   # delivery person user_id
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── Rating ────────────────────────────────────────────────────────────────────
# Collection: ratings

class RatingModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    user_id: str
    shop_id: str
    order_id: str
    # Rating values (1–5)
    overall_rating: float           # overall experience
    print_quality_rating: float     # quality of print
    speed_rating: float             # how fast
    service_rating: float           # staff/service
    # Review text
    review: Optional[str] = None
    # Editable (user can edit within 7 days)
    is_edited: bool = False
    edited_at: Optional[datetime] = None
    # Admin
    is_visible: bool = True         # shop admin can hide
    created_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── Shop Rating Summary ───────────────────────────────────────────────────────
# Collection: shop_ratings  (aggregated, updated on every new rating)

class ShopRatingSummaryModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    shop_id: str
    average_rating: float = 0.0
    total_ratings: int = 0
    rating_breakdown: dict = Field(default_factory=lambda: {
        "5": 0, "4": 0, "3": 0, "2": 0, "1": 0
    })
    updated_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


# ── Binding Pricing Config ────────────────────────────────────────────────────
# Collection: binding_configs  (per shop)

class BindingPricingModel(BaseModel):
    id: Optional[PyObjectId] = Field(alias="_id", default=None)
    shop_id: str
    spiral_cost: float = 30.0
    staple_cost: float = 5.0
    hard_cover_cost: float = 150.0
    soft_cover_cost: float = 80.0
    perfect_bound_cost: float = 200.0
    updated_at: datetime = Field(default_factory=utcnow)

    class Config:
        populate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}
