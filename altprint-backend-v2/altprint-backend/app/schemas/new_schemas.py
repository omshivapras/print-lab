"""
Alt Print – New Feature Schemas (v2)
Request/response schemas for all new features.
"""

from datetime import datetime
from typing import Optional, Any
from pydantic import BaseModel, Field
from app.models.new_models import (
    BindingType, PhotoSize, PhotoFinish,
    ProjectStatus, WalletTxType, PickupStatus, PrintCategory,
)


# ── Wallet Schemas ────────────────────────────────────────────────────────────

class WalletResponse(BaseModel):
    user_id: str
    balance: float
    total_credited: float
    total_debited: float
    updated_at: datetime


class WalletTransactionResponse(BaseModel):
    id: str
    type: WalletTxType
    amount: float
    balance_after: float
    description: str
    order_id: Optional[str]
    created_at: datetime


class WalletTransactionListResponse(BaseModel):
    transactions: list[WalletTransactionResponse]
    total: int
    current_balance: float


# ── Photo Print Schemas ───────────────────────────────────────────────────────

class PhotoPrintCreateRequest(BaseModel):
    shop_id: str
    photo_size: PhotoSize = PhotoSize.SIZE_4X6
    finish: PhotoFinish = PhotoFinish.glossy
    copies: int = Field(default=1, ge=1, le=100)
    custom_width_cm: Optional[float] = None
    custom_height_cm: Optional[float] = None
    notes: Optional[str] = None

    class Config:
        json_schema_extra = {
            "example": {
                "shop_id": "SHOP123",
                "photo_size": "4x6",
                "finish": "glossy",
                "copies": 2,
                "notes": "Birthday photo"
            }
        }


class PhotoPrintResponse(BaseModel):
    photo_id: str
    photo_size: PhotoSize
    finish: PhotoFinish
    copies: int
    price: float
    custom_width_cm: Optional[float]
    custom_height_cm: Optional[float]
    notes: Optional[str]
    created_at: datetime


class PhotoPricingResponse(BaseModel):
    photo_size: PhotoSize
    finish: PhotoFinish
    copies: int
    price_per_copy: float
    total_price: float


# ── Project Schemas ───────────────────────────────────────────────────────────

class ProjectCreateRequest(BaseModel):
    shop_id: str
    title: str
    file_ids: list[str]
    binding_type: BindingType = BindingType.SPIRAL
    notes: Optional[str] = None

    class Config:
        json_schema_extra = {
            "example": {
                "shop_id": "SHOP123",
                "title": "Computer Science Assignment",
                "file_ids": ["file_id_1", "file_id_2"],
                "binding_type": "spiral",
                "notes": "Need by tomorrow morning"
            }
        }


class ProjectResponse(BaseModel):
    project_id: str
    title: str
    status: ProjectStatus
    binding_type: BindingType
    file_ids: list[str]
    estimated_price: float
    final_price: float
    verification_note: Optional[str]
    rejection_reason: Optional[str]
    refund_issued: bool
    refund_amount: float
    notes: Optional[str]
    created_at: datetime
    updated_at: datetime


class ProjectVerifyRequest(BaseModel):
    project_id: str
    approved: bool
    note: Optional[str] = None
    rejection_reason: Optional[str] = None
    final_price: Optional[float] = None   # shop sets final price on approval


class ProjectStatusUpdate(BaseModel):
    status: ProjectStatus
    note: Optional[str] = None


# ── Pre-Prepared Project Schemas ──────────────────────────────────────────────

class PreparedProjectCreateRequest(BaseModel):
    title: str
    description: Optional[str] = None
    category: str
    base_price: float
    binding_options: list[BindingType] = Field(default_factory=list)
    is_editable: bool = True
    screenshot_protected: bool = True
    page_count: int = 0

    class Config:
        json_schema_extra = {
            "example": {
                "title": "Final Year Project Report Template",
                "description": "Standard VTU format project report",
                "category": "assignment",
                "base_price": 150.0,
                "binding_options": ["spiral", "hard_cover"],
                "is_editable": True,
                "screenshot_protected": True
            }
        }


class PreparedProjectResponse(BaseModel):
    project_id: str
    shop_id: str
    title: str
    description: Optional[str]
    category: str
    preview_image_url: str          # presigned URL for thumbnail
    base_price: float
    binding_options: list[BindingType]
    is_editable: bool
    screenshot_protected: bool
    page_count: int
    total_orders: int
    created_at: datetime


class PreparedProjectOrderRequest(BaseModel):
    prepared_project_id: str
    shop_id: str
    binding_type: BindingType = BindingType.SPIRAL
    copies: int = Field(default=1, ge=1)
    delivery_type: str = "pickup"
    delivery_address: Optional[str] = None
    notes: Optional[str] = None

    class Config:
        json_schema_extra = {
            "example": {
                "prepared_project_id": "proj_id_here",
                "shop_id": "SHOP123",
                "binding_type": "spiral",
                "copies": 1,
                "delivery_type": "pickup"
            }
        }


# ── Physical Pickup Schemas ───────────────────────────────────────────────────

class PickupCreateRequest(BaseModel):
    shop_id: str
    pickup_address: str
    pickup_latitude: float
    pickup_longitude: float
    document_description: str
    estimated_pages: int = Field(default=0, ge=0)
    binding_type: BindingType = BindingType.NONE
    preferred_pickup_time: Optional[datetime] = None
    notes: Optional[str] = None

    class Config:
        json_schema_extra = {
            "example": {
                "shop_id": "SHOP123",
                "pickup_address": "123 MG Road, Bengaluru",
                "pickup_latitude": 12.9716,
                "pickup_longitude": 77.5946,
                "document_description": "3 assignment papers, 1 land document",
                "estimated_pages": 20,
                "binding_type": "spiral",
                "notes": "Call before coming"
            }
        }


class PickupResponse(BaseModel):
    pickup_id: str
    status: PickupStatus
    pickup_address: str
    document_description: str
    estimated_pages: int
    binding_type: BindingType
    preferred_pickup_time: Optional[datetime]
    actual_pickup_time: Optional[datetime]
    pickup_fee: float
    print_price: float
    total_price: float
    notes: Optional[str]
    created_at: datetime
    updated_at: datetime


class PickupStatusUpdateRequest(BaseModel):
    status: PickupStatus
    note: Optional[str] = None
    actual_pickup_time: Optional[datetime] = None


# ── Rating Schemas ────────────────────────────────────────────────────────────

class RatingCreateRequest(BaseModel):
    shop_id: str
    order_id: str
    overall_rating: float = Field(..., ge=1, le=5)
    print_quality_rating: float = Field(..., ge=1, le=5)
    speed_rating: float = Field(..., ge=1, le=5)
    service_rating: float = Field(..., ge=1, le=5)
    review: Optional[str] = None

    class Config:
        json_schema_extra = {
            "example": {
                "shop_id": "SHOP123",
                "order_id": "order_id_here",
                "overall_rating": 4.5,
                "print_quality_rating": 5.0,
                "speed_rating": 4.0,
                "service_rating": 4.5,
                "review": "Great print quality, very fast service!"
            }
        }


class RatingUpdateRequest(BaseModel):
    overall_rating: Optional[float] = Field(None, ge=1, le=5)
    print_quality_rating: Optional[float] = Field(None, ge=1, le=5)
    speed_rating: Optional[float] = Field(None, ge=1, le=5)
    service_rating: Optional[float] = Field(None, ge=1, le=5)
    review: Optional[str] = None


class RatingResponse(BaseModel):
    rating_id: str
    shop_id: str
    order_id: str
    overall_rating: float
    print_quality_rating: float
    speed_rating: float
    service_rating: float
    review: Optional[str]
    is_edited: bool
    created_at: datetime


class ShopRatingSummaryResponse(BaseModel):
    shop_id: str
    average_rating: float
    total_ratings: int
    rating_breakdown: dict   # {"5": 10, "4": 5, "3": 2, "2": 1, "1": 0}


# ── Binding Schemas ───────────────────────────────────────────────────────────

class BindingPricingResponse(BaseModel):
    shop_id: str
    spiral_cost: float
    staple_cost: float
    hard_cover_cost: float
    soft_cover_cost: float
    perfect_bound_cost: float


class BindingPricingUpdateRequest(BaseModel):
    spiral_cost: Optional[float] = None
    staple_cost: Optional[float] = None
    hard_cover_cost: Optional[float] = None
    soft_cover_cost: Optional[float] = None
    perfect_bound_cost: Optional[float] = None


# ── Generic ───────────────────────────────────────────────────────────────────

class MessageResponse(BaseModel):
    message: str
    detail: Any = None
