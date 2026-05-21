"""
Alt Print – Physical Pickup, Pre-Prepared Projects & Binding Endpoints
"""

from fastapi import APIRouter, Depends, UploadFile, File, Form, Query
from typing import Optional
from bson import ObjectId

from app.middleware.auth import get_current_user, require_shop_admin
from app.models.models import UserModel
from app.models.new_models import PickupStatus, BindingType, utcnow
from app.services.prepared_project_service import (
    create_prepared_project, list_prepared_projects,
    get_prepared_project_file_url, order_prepared_project,
)
from app.schemas.new_schemas import (
    PickupCreateRequest, PickupResponse, PickupStatusUpdateRequest,
    PreparedProjectCreateRequest, PreparedProjectResponse,
    PreparedProjectOrderRequest, BindingPricingResponse,
    BindingPricingUpdateRequest, MessageResponse,
)
from app.core.database import get_db

# ── Physical Pickup Router ────────────────────────────────────────────────────
pickup_router = APIRouter(prefix="/api/v1/pickups", tags=["Physical Pickup"])


@pickup_router.post("/", response_model=PickupResponse, status_code=201)
async def request_pickup(
    body: PickupCreateRequest,
    current_user: UserModel = Depends(get_current_user),
):
    """
    User requests shop to physically pick up their document.
    Use when user has a physical paper to be printed/bound.

    Steps after request:
    1. Shop confirms pickup
    2. Delivery person picks up document
    3. Document brought to shop
    4. Printed/bound
    5. Delivered back (or user picks up)
    """
    from app.services.feature_flag_service import get_shop_config
    from app.utils.geo import validate_delivery_radius

    shop_conf = await get_shop_config(body.shop_id)
    if not shop_conf:
        from fastapi import HTTPException
        raise HTTPException(404, f"Shop '{body.shop_id}' not found")

    # Validate pickup location is within radius
    distance_km = validate_delivery_radius(
        shop_lat=shop_conf.lat,
        shop_lng=shop_conf.lng,
        user_lat=body.pickup_latitude,
        user_lng=body.pickup_longitude,
        radius_km=shop_conf.delivery_radius_km,
    )

    # Pickup fee = delivery fee (shop going to user)
    pickup_fee = round(20.0 + max(0, distance_km - 1) * 5.0, 2)

    db = get_db()
    from app.models.new_models import PickupModel
    pickup = PickupModel(
        user_id=str(current_user.id),
        shop_id=body.shop_id,
        pickup_address=body.pickup_address,
        pickup_latitude=body.pickup_latitude,
        pickup_longitude=body.pickup_longitude,
        document_description=body.document_description,
        estimated_pages=body.estimated_pages,
        binding_type=body.binding_type,
        preferred_pickup_time=body.preferred_pickup_time,
        pickup_fee=pickup_fee,
        notes=body.notes,
    )

    result = await db.pickups.insert_one(
        pickup.dict(by_alias=True, exclude_none=True)
    )

    # Notify shop
    try:
        from app.api.v1.endpoints.websocket import manager
        await manager.broadcast_to_shop(body.shop_id, {
            "event": "new_pickup_request",
            "pickup_id": str(result.inserted_id),
            "address": body.pickup_address,
            "document": body.document_description,
        })
    except Exception:
        pass

    return PickupResponse(
        pickup_id=str(result.inserted_id),
        status=PickupStatus.REQUESTED,
        pickup_address=body.pickup_address,
        document_description=body.document_description,
        estimated_pages=body.estimated_pages,
        binding_type=body.binding_type,
        preferred_pickup_time=body.preferred_pickup_time,
        actual_pickup_time=None,
        pickup_fee=pickup_fee,
        print_price=0.0,
        total_price=pickup_fee,
        notes=body.notes,
        created_at=utcnow(),
        updated_at=utcnow(),
    )


@pickup_router.get("/my-pickups", response_model=list[dict])
async def list_my_pickups(current_user: UserModel = Depends(get_current_user)):
    """List all pickup requests by current user."""
    db = get_db()
    cursor = db.pickups.find(
        {"user_id": str(current_user.id)}
    ).sort("created_at", -1).limit(20)
    pickups = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        pickups.append(doc)
    return pickups


@pickup_router.patch("/{pickup_id}/status", response_model=MessageResponse)
async def update_pickup_status(
    pickup_id: str,
    body: PickupStatusUpdateRequest,
    actor: UserModel = Depends(require_shop_admin),
):
    """Shop admin updates pickup status."""
    db = get_db()
    update: dict = {"status": body.status, "updated_at": utcnow()}
    if body.actual_pickup_time:
        update["actual_pickup_time"] = body.actual_pickup_time

    doc = await db.pickups.find_one_and_update(
        {"_id": ObjectId(pickup_id)},
        {"$set": update},
        return_document=True,
    )
    if not doc:
        from fastapi import HTTPException
        raise HTTPException(404, "Pickup not found")

    # Notify user
    try:
        from app.api.v1.endpoints.websocket import manager
        await manager.broadcast_to_user(doc["user_id"], {
            "event": "pickup_status_update",
            "pickup_id": pickup_id,
            "status": body.status,
            "note": body.note,
        })
    except Exception:
        pass

    return {"message": f"Pickup status updated to '{body.status}'"}


# ── Pre-Prepared Projects Router ──────────────────────────────────────────────
prepared_router = APIRouter(prefix="/api/v1/prepared-projects", tags=["Pre-Prepared Projects"])


@prepared_router.get("/", response_model=list[dict])
async def browse_prepared_projects(
    shop_id: str = Query(...),
    category: Optional[str] = Query(None),
    limit: int = Query(20, le=50),
    skip: int = Query(0),
):
    """
    Browse prepared project templates available at a shop.
    No auth required – users can browse before logging in.
    Returns preview thumbnails only (no actual files).
    """
    return await list_prepared_projects(
        shop_id=shop_id,
        category=category,
        limit=limit,
        skip=skip,
    )


@prepared_router.post("/order", response_model=dict)
async def order_prepared(
    body: PreparedProjectOrderRequest,
    current_user: UserModel = Depends(get_current_user),
):
    """
    Order a pre-prepared project template.
    Choose binding type, copies, delivery.
    Proceed to payment after this.
    """
    return await order_prepared_project(str(current_user.id), body)


@prepared_router.get("/{project_id}/file-url")
async def get_file_access_url(
    project_id: str,
    order_id: str = Query(...),
    current_user: UserModel = Depends(get_current_user),
):
    """
    Get temporary URL to view the prepared project file.
    ONLY available after confirmed payment.
    URL expires in 30 minutes.
    Screenshot protection is active on this content.
    """
    url = await get_prepared_project_file_url(
        project_id=project_id,
        user_id=str(current_user.id),
        order_id=order_id,
    )
    return {
        "url": url,
        "expires_in_minutes": 30,
        "screenshot_protected": True,
        "message": "Screenshots and screen recording are not allowed for this content.",
    }


@prepared_router.post("/admin/upload", response_model=dict, status_code=201)
async def upload_prepared_project(
    shop_id: str = Form(...),
    title: str = Form(...),
    description: Optional[str] = Form(None),
    category: str = Form(...),
    base_price: float = Form(...),
    binding_options: str = Form("spiral,hard_cover"),
    is_editable: bool = Form(True),
    screenshot_protected: bool = Form(True),
    preview_image: UploadFile = File(...),
    project_file: UploadFile = File(...),
    actor: UserModel = Depends(require_shop_admin),
):
    """Shop admin uploads a new prepared project template."""
    from app.middleware.auth import require_shop_ownership
    await require_shop_ownership(shop_id, actor)

    from app.services.storage_service import upload_encrypted_file

    # Upload preview image
    preview_bytes = await preview_image.read()
    preview_result = await upload_encrypted_file(
        file_bytes=preview_bytes,
        original_filename=preview_image.filename or "preview.jpg",
        user_id=str(actor.id),
        mime_type="image/jpeg",
    )

    # Upload project file (encrypted)
    project_bytes = await project_file.read()
    project_result = await upload_encrypted_file(
        file_bytes=project_bytes,
        original_filename=project_file.filename or "project.pdf",
        user_id=str(actor.id),
        mime_type="application/pdf",
    )

    # Parse binding options
    binding_list = [
        BindingType(b.strip())
        for b in binding_options.split(",")
        if b.strip()
    ]

    body = PreparedProjectCreateRequest(
        title=title,
        description=description,
        category=category,
        base_price=base_price,
        binding_options=binding_list,
        is_editable=is_editable,
        screenshot_protected=screenshot_protected,
    )

    project = await create_prepared_project(
        shop_id=shop_id,
        admin_user_id=str(actor.id),
        body=body,
        preview_image_path=preview_result["s3_key"],
        file_path=project_result["s3_key"],
    )

    return {
        "project_id": str(project.id),
        "title": project.title,
        "message": "Prepared project uploaded successfully",
    }


# ── Binding Pricing Router ────────────────────────────────────────────────────
binding_router = APIRouter(prefix="/api/v1/binding", tags=["Binding"])


@binding_router.get("/pricing/{shop_id}", response_model=BindingPricingResponse)
async def get_binding_pricing(shop_id: str):
    """
    Get binding pricing for a shop.
    No auth required – frontend shows prices to users before order.
    """
    db = get_db()
    doc = await db.binding_configs.find_one({"shop_id": shop_id})
    from app.models.new_models import BindingPricingModel
    config = BindingPricingModel(**doc) if doc else BindingPricingModel(shop_id=shop_id)

    return BindingPricingResponse(
        shop_id=shop_id,
        spiral_cost=config.spiral_cost,
        staple_cost=config.staple_cost,
        hard_cover_cost=config.hard_cover_cost,
        soft_cover_cost=config.soft_cover_cost,
        perfect_bound_cost=config.perfect_bound_cost,
    )


@binding_router.put("/pricing/{shop_id}", response_model=MessageResponse)
async def update_binding_pricing(
    shop_id: str,
    body: BindingPricingUpdateRequest,
    actor: UserModel = Depends(require_shop_admin),
):
    """Shop admin updates binding costs."""
    from app.middleware.auth import require_shop_ownership
    await require_shop_ownership(shop_id, actor)

    db = get_db()
    patch = {k: v for k, v in body.dict().items() if v is not None}
    patch["updated_at"] = utcnow()

    await db.binding_configs.update_one(
        {"shop_id": shop_id},
        {"$set": patch, "$setOnInsert": {"shop_id": shop_id}},
        upsert=True,
    )
    return {"message": "Binding pricing updated successfully."}


@binding_router.get("/types", response_model=list[dict])
async def list_binding_types():
    """
    List all available binding types with descriptions.
    No auth required. Frontend shows these in order flow.
    """
    return [
        {"type": "none",          "label": "No Binding",      "description": "Loose pages",                     "icon": "📄"},
        {"type": "staple",        "label": "Staple",          "description": "Stapled corner or side",           "icon": "📎"},
        {"type": "spiral",        "label": "Spiral Binding",  "description": "Wire/plastic spiral",              "icon": "🌀"},
        {"type": "soft_cover",    "label": "Soft Cover",      "description": "Laminated soft cover binding",     "icon": "📓"},
        {"type": "hard_cover",    "label": "Hard Cover",      "description": "Hardbound premium binding",        "icon": "📚"},
        {"type": "perfect_bound", "label": "Perfect Binding", "description": "Book-style glued spine",           "icon": "📖"},
    ]
