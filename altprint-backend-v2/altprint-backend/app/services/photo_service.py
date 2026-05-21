"""
Alt Print – Photo Print Service
Handles photo print uploads, size selection, pricing.
Supports: 4x6, A4, Custom sizes with Glossy/Matte finish.
"""

from typing import Optional
from fastapi import HTTPException
from bson import ObjectId

from app.core.database import get_db
from app.models.new_models import PhotoPrintModel, PhotoSize, PhotoFinish, utcnow
from app.schemas.new_schemas import PhotoPrintCreateRequest


# ── Photo Pricing Config ──────────────────────────────────────────────────────
# Default prices per copy (shop can override via pricing config)

PHOTO_BASE_PRICES = {
    PhotoSize.SIZE_4X6: {
        PhotoFinish.glossy: 15.0,   # ₹15 per 4x6 glossy
        PhotoFinish.matte:  18.0,   # ₹18 per 4x6 matte
    },
    PhotoSize.SIZE_A4: {
        PhotoFinish.glossy: 40.0,   # ₹40 per A4 glossy
        PhotoFinish.matte:  50.0,   # ₹50 per A4 matte
    },
    PhotoSize.CUSTOM: {
        PhotoFinish.glossy: 60.0,   # ₹60 base for custom (per copy)
        PhotoFinish.matte:  75.0,
    },
}


def calculate_photo_price(
    photo_size: PhotoSize,
    finish: PhotoFinish,
    copies: int,
    custom_width_cm: Optional[float] = None,
    custom_height_cm: Optional[float] = None,
) -> float:
    """
    Calculate total price for a photo print order.
    Custom size: base price × (area / standard A4 area) × copies
    """
    base = PHOTO_BASE_PRICES[photo_size][finish]

    if photo_size == PhotoSize.CUSTOM:
        if not custom_width_cm or not custom_height_cm:
            raise HTTPException(400, "Custom size requires width and height in cm")
        # A4 area = 21 × 29.7 = 623.7 cm²
        a4_area = 21.0 * 29.7
        custom_area = custom_width_cm * custom_height_cm
        area_ratio = custom_area / a4_area
        base = base * max(area_ratio, 0.5)  # minimum 50% of A4 price

    return round(base * copies, 2)


async def create_photo_print(
    user_id: str,
    storage_path: str,
    original_filename: str,
    body: PhotoPrintCreateRequest,
) -> PhotoPrintModel:
    """Save photo print record to DB after upload."""
    db = get_db()

    price = calculate_photo_price(
        body.photo_size,
        body.finish,
        body.copies,
        body.custom_width_cm,
        body.custom_height_cm,
    )

    photo = PhotoPrintModel(
        user_id=user_id,
        storage_path=storage_path,
        original_filename=original_filename,
        photo_size=body.photo_size,
        finish=body.finish,
        copies=body.copies,
        custom_width_cm=body.custom_width_cm,
        custom_height_cm=body.custom_height_cm,
        price=price,
        shop_id=body.shop_id,
        notes=body.notes,
    )

    result = await db.photo_prints.insert_one(
        photo.dict(by_alias=True, exclude_none=True)
    )
    photo.id = result.inserted_id
    return photo


async def get_photo_print(photo_id: str, user_id: str) -> PhotoPrintModel:
    db = get_db()
    doc = await db.photo_prints.find_one({
        "_id": ObjectId(photo_id),
        "user_id": user_id,
    })
    if not doc:
        raise HTTPException(404, "Photo print not found")
    return PhotoPrintModel(**doc)


async def get_my_photo_prints(user_id: str, limit: int = 20) -> list[PhotoPrintModel]:
    db = get_db()
    cursor = db.photo_prints.find(
        {"user_id": user_id}
    ).sort("created_at", -1).limit(limit)
    return [PhotoPrintModel(**doc) async for doc in cursor]
