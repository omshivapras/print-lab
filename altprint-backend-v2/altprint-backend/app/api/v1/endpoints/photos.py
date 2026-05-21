"""
Alt Print – Photo Print Endpoints
Upload photos, select size (4x6 / A4 / Custom),
choose finish (Glossy / Matte), set copies.
"""

from fastapi import APIRouter, Depends, UploadFile, File, Form
from typing import Optional
from app.middleware.auth import get_current_user
from app.models.models import UserModel
from app.models.new_models import PhotoSize, PhotoFinish
from app.services.photo_service import (
    create_photo_print, get_photo_print,
    get_my_photo_prints, calculate_photo_price,
)
from app.services.storage_service import upload_encrypted_file
from app.schemas.new_schemas import (
    PhotoPrintCreateRequest, PhotoPrintResponse,
    PhotoPricingResponse, MessageResponse,
)

router = APIRouter(prefix="/api/v1/photos", tags=["Photo Print"])

ALLOWED_PHOTO_TYPES = {"jpg", "jpeg", "png"}
MAX_PHOTO_SIZE_MB = 20


@router.post("/upload", response_model=PhotoPrintResponse, status_code=201)
async def upload_photo(
    shop_id: str = Form(...),
    photo_size: PhotoSize = Form(PhotoSize.SIZE_4X6),
    finish: PhotoFinish = Form(PhotoFinish.glossy),
    copies: int = Form(1),
    custom_width_cm: Optional[float] = Form(None),
    custom_height_cm: Optional[float] = Form(None),
    notes: Optional[str] = Form(None),
    photo: UploadFile = File(...),
    current_user: UserModel = Depends(get_current_user),
):
    """
    Upload a photo for printing.

    Supported sizes:
    - 4×6 (standard photo size)
    - A4 (full page photo)
    - Custom (specify width and height in cm)

    Finish options:
    - Glossy (shiny, vibrant colors)
    - Matte (non-shiny, professional look)
    """
    # Validate file type
    filename = photo.filename or "photo.jpg"
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_PHOTO_TYPES:
        from fastapi import HTTPException
        raise HTTPException(400, f"Only JPG and PNG photos allowed. Got: .{ext}")

    file_bytes = await photo.read()

    # Size check
    if len(file_bytes) > MAX_PHOTO_SIZE_MB * 1024 * 1024:
        from fastapi import HTTPException
        raise HTTPException(400, f"Photo too large. Max {MAX_PHOTO_SIZE_MB}MB")

    # Upload to S3 (encrypted)
    s3_result = await upload_encrypted_file(
        file_bytes=file_bytes,
        original_filename=filename,
        user_id=str(current_user.id),
        mime_type=f"image/{ext}",
    )

    body = PhotoPrintCreateRequest(
        shop_id=shop_id,
        photo_size=photo_size,
        finish=finish,
        copies=copies,
        custom_width_cm=custom_width_cm,
        custom_height_cm=custom_height_cm,
        notes=notes,
    )

    photo_record = await create_photo_print(
        user_id=str(current_user.id),
        storage_path=s3_result["s3_key"],
        original_filename=filename,
        body=body,
    )

    return PhotoPrintResponse(
        photo_id=str(photo_record.id),
        photo_size=photo_record.photo_size,
        finish=photo_record.finish,
        copies=photo_record.copies,
        price=photo_record.price,
        custom_width_cm=photo_record.custom_width_cm,
        custom_height_cm=photo_record.custom_height_cm,
        notes=photo_record.notes,
        created_at=photo_record.created_at,
    )


@router.get("/price-estimate", response_model=PhotoPricingResponse)
async def estimate_photo_price(
    photo_size: PhotoSize,
    finish: PhotoFinish,
    copies: int = 1,
    custom_width_cm: Optional[float] = None,
    custom_height_cm: Optional[float] = None,
    current_user: UserModel = Depends(get_current_user),
):
    """
    Get price estimate for a photo print before uploading.
    Frontend calls this when user changes size/finish/copies.
    """
    from app.services.photo_service import PHOTO_BASE_PRICES
    per_copy = PHOTO_BASE_PRICES[photo_size][finish]
    total = calculate_photo_price(
        photo_size, finish, copies, custom_width_cm, custom_height_cm
    )

    return PhotoPricingResponse(
        photo_size=photo_size,
        finish=finish,
        copies=copies,
        price_per_copy=per_copy,
        total_price=total,
    )


@router.get("/my-photos", response_model=list[PhotoPrintResponse])
async def list_my_photos(current_user: UserModel = Depends(get_current_user)):
    """List all photo prints uploaded by current user."""
    photos = await get_my_photo_prints(str(current_user.id))
    return [
        PhotoPrintResponse(
            photo_id=str(p.id),
            photo_size=p.photo_size,
            finish=p.finish,
            copies=p.copies,
            price=p.price,
            custom_width_cm=p.custom_width_cm,
            custom_height_cm=p.custom_height_cm,
            notes=p.notes,
            created_at=p.created_at,
        )
        for p in photos
    ]


@router.get("/{photo_id}", response_model=PhotoPrintResponse)
async def get_photo(photo_id: str, current_user: UserModel = Depends(get_current_user)):
    """Get details of a specific photo print."""
    photo = await get_photo_print(photo_id, str(current_user.id))
    return PhotoPrintResponse(
        photo_id=str(photo.id),
        photo_size=photo.photo_size,
        finish=photo.finish,
        copies=photo.copies,
        price=photo.price,
        custom_width_cm=photo.custom_width_cm,
        custom_height_cm=photo.custom_height_cm,
        notes=photo.notes,
        created_at=photo.created_at,
    )
