"""
Alt Print – File Upload Endpoints
Handles multi-file upload with:
- Type & size validation
- Automatic page count detection
- AES-256 encryption before S3 upload
- Per-file customization (copies, B&W/Color, binding, etc.)
- Auto-delete metadata (7 days)
"""

import json
from datetime import timedelta
from typing import Optional
from fastapi import APIRouter, UploadFile, File, Form, Depends, HTTPException
from bson import ObjectId

from app.core.database import get_db
from app.middleware.auth import get_current_user
from app.models.models import FileModel, FileCustomization, utcnow
from app.schemas.schemas import FileUploadResponse, FileMetadataResponse, FileCustomizationRequest
from app.services.storage_service import upload_encrypted_file
from app.services.pricing_service import get_pricing_config, calculate_file_price
from app.utils.file_processor import get_file_metadata
from app.config.settings import get_settings

settings = get_settings()
router = APIRouter(prefix="/api/v1/files", tags=["File Upload"])

ALLOWED_EXTENSIONS = {"pdf", "docx", "jpg", "jpeg", "png"}
MAX_SIZE_BYTES = settings.MAX_FILE_SIZE_MB * 1024 * 1024


def _validate_file(filename: str, size: int) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, f"File type '.{ext}' not allowed. Allowed: {ALLOWED_EXTENSIONS}")
    if size > MAX_SIZE_BYTES:
        raise HTTPException(400, f"File too large. Max size: {settings.MAX_FILE_SIZE_MB} MB")
    return ext


@router.post("/upload", response_model=list[FileUploadResponse], status_code=201)
async def upload_files(
    shop_id: str = Form(..., description="Target shop ID"),
    files: list[UploadFile] = File(..., description="One or more files to upload"),
    customizations: Optional[str] = Form(
        None,
        description="JSON array of customization objects (one per file). "
                    "If omitted, defaults are used for all files.",
    ),
    current_user=Depends(get_current_user),
):
    """
    Upload one or more documents for printing.

    Each file is:
    1. Validated (type + size)
    2. Page count detected automatically
    3. AES-256 encrypted
    4. Uploaded to S3/R2 with a hashed filename
    5. Stored in MongoDB with 7-day auto-delete TTL
    6. Price calculated based on shop pricing config

    Returns metadata + price for each file.
    """
    if not files:
        raise HTTPException(400, "No files provided")
    if len(files) > 20:
        raise HTTPException(400, "Maximum 20 files per upload")

    # Parse customizations
    custom_list: list[dict] = []
    if customizations:
        try:
            custom_list = json.loads(customizations)
        except json.JSONDecodeError:
            raise HTTPException(400, "Invalid customizations JSON")

    pricing_config = await get_pricing_config(shop_id)
    db = get_db()
    user_id = str(current_user.id)
    delete_after = utcnow() + timedelta(days=settings.FILE_AUTO_DELETE_DAYS)

    results: list[FileUploadResponse] = []

    for i, upload in enumerate(files):
        # Read file bytes
        file_bytes = await upload.read()

        # Validate
        ext = _validate_file(upload.filename or "unknown", len(file_bytes))

        # Get metadata (page count, size, type)
        meta = get_file_metadata(file_bytes, upload.filename or f"file.{ext}")

        # Parse per-file customization
        if i < len(custom_list):
            try:
                cust = FileCustomizationRequest(**custom_list[i])
            except Exception:
                cust = FileCustomizationRequest()
        else:
            cust = FileCustomizationRequest()

        customization = FileCustomization(**cust.dict())

        # Calculate price for this file
        file_total, _ = calculate_file_price(meta["page_count"], customization, pricing_config)

        # Encrypt + upload to S3
        s3_result = await upload_encrypted_file(
            file_bytes=file_bytes,
            original_filename=upload.filename or f"file_{i}.{ext}",
            user_id=user_id,
            mime_type=meta["mime_type"],
        )

        # Save file record to MongoDB
        file_doc = FileModel(
            user_id=user_id,
            original_filename=upload.filename or f"file_{i}.{ext}",
            encrypted_filename=s3_result["encrypted_filename"],
            s3_key=s3_result["s3_key"],
            file_type=meta["file_type"],
            file_size_bytes=meta["file_size_bytes"],
            page_count=meta["page_count"],
            mime_type=meta["mime_type"],
            customization=customization,
            file_price=file_total,
            delete_after=delete_after,
        )
        result = await db.files.insert_one(file_doc.dict(by_alias=True, exclude_none=True))

        results.append(FileUploadResponse(
            file_id=str(result.inserted_id),
            original_filename=upload.filename or f"file_{i}.{ext}",
            file_type=meta["file_type"],
            file_size_bytes=meta["file_size_bytes"],
            page_count=meta["page_count"],
            customization=cust,
            file_price=file_total,
            delete_after=delete_after,
            message="File uploaded and encrypted successfully",
        ))

    return results


@router.get("/my-files", response_model=list[FileMetadataResponse])
async def list_my_files(current_user=Depends(get_current_user)):
    """List all files uploaded by the current user (not yet deleted)."""
    db = get_db()
    cursor = db.files.find({
        "user_id": str(current_user.id),
        "is_deleted": False,
    }).sort("created_at", -1).limit(50)

    files = []
    async for doc in cursor:
        cust = doc.get("customization", {})
        files.append(FileMetadataResponse(
            file_id=str(doc["_id"]),
            original_filename=doc["original_filename"],
            file_type=doc["file_type"],
            file_size_bytes=doc["file_size_bytes"],
            page_count=doc["page_count"],
            customization=FileCustomizationRequest(**cust),
            file_price=doc.get("file_price", 0.0),
            created_at=doc["created_at"],
        ))
    return files


@router.get("/{file_id}", response_model=FileMetadataResponse)
async def get_file_info(file_id: str, current_user=Depends(get_current_user)):
    """Get metadata for a specific uploaded file."""
    db = get_db()
    doc = await db.files.find_one({"_id": ObjectId(file_id), "user_id": str(current_user.id)})
    if not doc:
        raise HTTPException(404, "File not found")

    cust = doc.get("customization", {})
    return FileMetadataResponse(
        file_id=str(doc["_id"]),
        original_filename=doc["original_filename"],
        file_type=doc["file_type"],
        file_size_bytes=doc["file_size_bytes"],
        page_count=doc["page_count"],
        customization=FileCustomizationRequest(**cust),
        file_price=doc.get("file_price", 0.0),
        created_at=doc["created_at"],
    )


@router.put("/{file_id}/customize", response_model=FileMetadataResponse)
async def update_file_customization(
    file_id: str,
    customization: FileCustomizationRequest,
    shop_id: str,
    current_user=Depends(get_current_user),
):
    """Update print customization for an uploaded file (before order creation)."""
    db = get_db()
    doc = await db.files.find_one({
        "_id": ObjectId(file_id),
        "user_id": str(current_user.id),
        "order_id": None,  # can only update if not yet in an order
        "is_deleted": False,
    })
    if not doc:
        raise HTTPException(404, "File not found or already in an order")

    pricing_config = await get_pricing_config(shop_id)
    new_cust = FileCustomization(**customization.dict())
    file_total, _ = calculate_file_price(doc["page_count"], new_cust, pricing_config)

    await db.files.update_one(
        {"_id": ObjectId(file_id)},
        {"$set": {"customization": new_cust.dict(), "file_price": file_total}},
    )

    return FileMetadataResponse(
        file_id=file_id,
        original_filename=doc["original_filename"],
        file_type=doc["file_type"],
        file_size_bytes=doc["file_size_bytes"],
        page_count=doc["page_count"],
        customization=customization,
        file_price=file_total,
        created_at=doc["created_at"],
    )


@router.delete("/{file_id}", response_model=dict)
async def delete_file(file_id: str, current_user=Depends(get_current_user)):
    """Manually delete a file before the 7-day auto-delete."""
    from app.services.storage_service import delete_file_from_s3
    db = get_db()
    doc = await db.files.find_one({"_id": ObjectId(file_id), "user_id": str(current_user.id)})
    if not doc:
        raise HTTPException(404, "File not found")

    # Delete from S3
    await delete_file_from_s3(doc["s3_key"])

    # Mark as deleted in DB
    await db.files.update_one(
        {"_id": ObjectId(file_id)},
        {"$set": {"is_deleted": True}},
    )
    return {"message": "File deleted successfully"}
