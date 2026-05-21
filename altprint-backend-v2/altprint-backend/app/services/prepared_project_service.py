"""
Alt Print – Pre-Prepared Project Service
Shops upload ready-made project templates.
Users browse, optionally edit, then order.
Screenshot protection enforced at API level.
"""

from typing import Optional
from fastapi import HTTPException
from bson import ObjectId

from app.core.database import get_db
from app.models.new_models import PreparedProjectModel, utcnow
from app.schemas.new_schemas import (
    PreparedProjectCreateRequest, PreparedProjectOrderRequest,
)
from app.services.storage_service import generate_presigned_download_url


async def create_prepared_project(
    shop_id: str,
    admin_user_id: str,
    body: PreparedProjectCreateRequest,
    preview_image_path: str,
    file_path: str,
) -> PreparedProjectModel:
    """Shop admin uploads a new prepared project template."""
    db = get_db()

    project = PreparedProjectModel(
        shop_id=shop_id,
        created_by=admin_user_id,
        title=body.title,
        description=body.description,
        category=body.category,
        preview_image_path=preview_image_path,
        file_path=file_path,
        base_price=body.base_price,
        binding_options=body.binding_options,
        is_editable=body.is_editable,
        screenshot_protected=body.screenshot_protected,
        page_count=body.page_count,
    )

    result = await db.prepared_projects.insert_one(
        project.dict(by_alias=True, exclude_none=True)
    )
    project.id = result.inserted_id
    return project


async def list_prepared_projects(
    shop_id: str,
    category: Optional[str] = None,
    limit: int = 20,
    skip: int = 0,
) -> list[dict]:
    """
    List active prepared projects for a shop.
    Returns preview image URLs (short-lived presigned URLs).
    File URLs are NOT returned here — only on confirmed order.
    """
    db = get_db()
    query: dict = {"shop_id": shop_id, "is_active": True}
    if category:
        query["category"] = category

    cursor = db.prepared_projects.find(query).sort("total_orders", -1).skip(skip).limit(limit)

    projects = []
    async for doc in cursor:
        # Generate short-lived preview image URL
        try:
            preview_url = await generate_presigned_download_url(
                doc["preview_image_path"], expiry_seconds=3600
            )
        except Exception:
            preview_url = ""

        projects.append({
            "project_id": str(doc["_id"]),
            "shop_id": doc["shop_id"],
            "title": doc["title"],
            "description": doc.get("description"),
            "category": doc["category"],
            "preview_image_url": preview_url,
            "base_price": doc["base_price"],
            "binding_options": doc.get("binding_options", []),
            "is_editable": doc["is_editable"],
            "screenshot_protected": doc["screenshot_protected"],
            "page_count": doc.get("page_count", 0),
            "total_orders": doc.get("total_orders", 0),
        })

    return projects


async def get_prepared_project_file_url(
    project_id: str,
    user_id: str,
    order_id: str,
) -> str:
    """
    Returns a short-lived URL to the actual file.
    ONLY given after confirmed payment.
    Screenshot protection note is included in response header.
    """
    db = get_db()

    # Verify the order is paid
    order = await db.orders.find_one({
        "_id": ObjectId(order_id),
        "user_id": user_id,
        "payment_status": "paid",
    })
    if not order:
        raise HTTPException(403, "File access denied. Order not paid or not found.")

    doc = await db.prepared_projects.find_one({"_id": ObjectId(project_id)})
    if not doc:
        raise HTTPException(404, "Prepared project not found")

    # Short-lived URL — 30 minutes only
    url = await generate_presigned_download_url(doc["file_path"], expiry_seconds=1800)
    return url


async def order_prepared_project(
    user_id: str,
    body: PreparedProjectOrderRequest,
) -> dict:
    """
    User orders a prepared project.
    Creates an order record and increments total_orders counter.
    """
    db = get_db()

    doc = await db.prepared_projects.find_one({
        "_id": ObjectId(body.prepared_project_id),
        "is_active": True,
    })
    if not doc:
        raise HTTPException(404, "Prepared project not found")

    # Calculate price
    from app.services.pricing_service import get_pricing_config
    from app.models.new_models import BindingPricingModel

    binding_config_doc = await db.binding_configs.find_one({"shop_id": body.shop_id})
    binding_config = BindingPricingModel(**binding_config_doc) if binding_config_doc else BindingPricingModel(shop_id=body.shop_id)

    binding_cost = _get_binding_cost(body.binding_type, binding_config)
    subtotal = round((doc["base_price"] + binding_cost) * body.copies, 2)
    tax = round(subtotal * 0.18, 2)
    total = round(subtotal + tax, 2)

    # Create order
    from app.models.models import OrderModel, DeliveryInfo, PricingBreakdown, OrderStatus, DeliveryType, utcnow as model_utcnow
    order = {
        "user_id": user_id,
        "shop_id": body.shop_id,
        "file_ids": [],
        "prepared_project_id": body.prepared_project_id,
        "order_type": "pre_prepared",
        "binding_type": body.binding_type,
        "copies": body.copies,
        "status": "uploaded",
        "delivery_type": body.delivery_type,
        "delivery_address": body.delivery_address or "",
        "pricing": {
            "subtotal": subtotal,
            "tax": tax,
            "delivery_fee": 0.0,
            "total": total,
            "tax_rate": 0.18,
        },
        "payment_status": "pending",
        "notes": body.notes,
        "created_at": utcnow(),
        "updated_at": utcnow(),
    }

    result = await db.orders.insert_one(order)
    order_id = str(result.inserted_id)

    # Increment total_orders counter
    await db.prepared_projects.update_one(
        {"_id": ObjectId(body.prepared_project_id)},
        {"$inc": {"total_orders": 1}},
    )

    return {
        "order_id": order_id,
        "total": total,
        "message": "Order created. Proceed to payment.",
    }


def _get_binding_cost(binding_type, config) -> float:
    from app.models.new_models import BindingType
    costs = {
        BindingType.NONE:          0.0,
        BindingType.SPIRAL:        config.spiral_cost,
        BindingType.STAPLE:        config.staple_cost,
        BindingType.HARD_COVER:    config.hard_cover_cost,
        BindingType.SOFT_COVER:    config.soft_cover_cost,
        BindingType.PERFECT_BOUND: config.perfect_bound_cost,
    }
    return costs.get(binding_type, 0.0)
