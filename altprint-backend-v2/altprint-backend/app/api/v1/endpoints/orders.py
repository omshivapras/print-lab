"""
Alt Print – Order Management Endpoints
Create orders, track status, view history, cancel orders.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from bson import ObjectId
from typing import Optional

from app.core.database import get_db
from app.middleware.auth import get_current_user, require_any_admin
from app.models.models import OrderModel, DeliveryInfo, PricingBreakdown, OrderStatus, utcnow
from app.schemas.schemas import (
    CreateOrderRequest, OrderStatusResponse, OrderListResponse,
    UpdateOrderStatusRequest, PriceCalculateRequest, PriceCalculateResponse, MessageResponse,
)
from app.services.pricing_service import calculate_order_price
from app.services.feature_flag_service import get_shop_config
from app.utils.geo import validate_delivery_radius
from app.models.models import DeliveryType, FileCustomization

router = APIRouter(prefix="/api/v1/orders", tags=["Orders"])


@router.post("/price-estimate", response_model=PriceCalculateResponse)
async def estimate_price(body: PriceCalculateRequest, current_user=Depends(get_current_user)):
    """
    Calculate order price before placing it.
    Frontend calls this to show a price breakdown before payment.
    """
    customizations = [FileCustomization(**f.dict()) for f in body.files]
    return await calculate_order_price(
        shop_id=body.shop_id,
        files_customization=customizations,
        page_counts=body.page_counts,
        delivery_type=body.delivery_type,
        delivery_distance_km=body.delivery_distance_km,
    )


@router.post("/", response_model=OrderStatusResponse, status_code=201)
async def create_order(body: CreateOrderRequest, current_user=Depends(get_current_user)):
    """
    Create a new print order from uploaded files.
    Validates:
    - All file IDs belong to the current user
    - Delivery address is within shop radius
    - Calculates final price
    """
    db = get_db()
    user_id = str(current_user.id)

    # Validate file ownership
    file_docs = []
    for fid in body.file_ids:
        try:
            doc = await db.files.find_one({
                "_id": ObjectId(fid),
                "user_id": user_id,
                "is_deleted": False,
                "order_id": None,
            })
        except Exception:
            raise HTTPException(400, f"Invalid file ID: {fid}")
        if not doc:
            raise HTTPException(404, f"File {fid} not found or already used in another order")
        file_docs.append(doc)

    # Geo validation for home delivery
    delivery_fee = 0.0
    distance_km = 0.0
    shop_conf = await get_shop_config(body.shop_id)
    if not shop_conf:
        raise HTTPException(404, f"Shop '{body.shop_id}' not found")

    if body.delivery_type == DeliveryType.HOME_DELIVERY:
        if not body.delivery_latitude or not body.delivery_longitude:
            raise HTTPException(400, "Delivery coordinates required for home delivery")
        distance_km = validate_delivery_radius(
            shop_lat=shop_conf.lat,
            shop_lng=shop_conf.lng,
            user_lat=body.delivery_latitude,
            user_lng=body.delivery_longitude,
            radius_km=shop_conf.delivery_radius_km,
        )

    # Calculate pricing
    customizations = [FileCustomization(**doc["customization"]) for doc in file_docs]
    page_counts = [doc["page_count"] for doc in file_docs]

    price_result = await calculate_order_price(
        shop_id=body.shop_id,
        files_customization=customizations,
        page_counts=page_counts,
        delivery_type=body.delivery_type,
        delivery_distance_km=distance_km,
    )

    delivery_info = DeliveryInfo(
        delivery_type=body.delivery_type,
        address=body.delivery_address,
        latitude=body.delivery_latitude,
        longitude=body.delivery_longitude,
        delivery_fee=price_result.delivery_fee,
        distance_km=distance_km,
    )

    pricing = PricingBreakdown(
        subtotal=price_result.subtotal,
        tax=price_result.tax,
        delivery_fee=price_result.delivery_fee,
        total=price_result.total,
        tax_rate=price_result.tax_rate,
    )

    order = OrderModel(
        user_id=user_id,
        shop_id=body.shop_id,
        file_ids=body.file_ids,
        status=OrderStatus.UPLOADED,
        delivery_info=delivery_info,
        pricing=pricing,
        special_instructions=body.special_instructions,
    )

    result = await db.orders.insert_one(order.dict(by_alias=True, exclude_none=True))
    order_id = str(result.inserted_id)

    # Link files to this order
    for fid in body.file_ids:
        await db.files.update_one({"_id": ObjectId(fid)}, {"$set": {"order_id": order_id}})

    return OrderStatusResponse(
        order_id=order_id,
        status=order.status,
        delivery_info=delivery_info,
        pricing=pricing,
        payment_status=None,
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


@router.get("/my-orders", response_model=OrderListResponse)
async def list_my_orders(
    status: Optional[OrderStatus] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=50),
    current_user=Depends(get_current_user),
):
    """List orders for the current user with optional status filter."""
    db = get_db()
    query: dict = {"user_id": str(current_user.id)}
    if status:
        query["status"] = status

    skip = (page - 1) * limit
    total = await db.orders.count_documents(query)
    cursor = db.orders.find(query).sort("created_at", -1).skip(skip).limit(limit)

    orders = []
    async for doc in cursor:
        payment_status = None
        if doc.get("payment_id"):
            pay = await db.payments.find_one({"razorpay_payment_id": doc["payment_id"]})
            if pay:
                payment_status = pay.get("status")

        orders.append(OrderStatusResponse(
            order_id=str(doc["_id"]),
            status=doc["status"],
            delivery_info=DeliveryInfo(**doc.get("delivery_info", {})),
            pricing=PricingBreakdown(**doc.get("pricing", {})),
            payment_status=payment_status,
            created_at=doc["created_at"],
            updated_at=doc["updated_at"],
        ))

    return OrderListResponse(orders=orders, total=total, page=page, limit=limit)


@router.get("/{order_id}", response_model=OrderStatusResponse)
async def get_order(order_id: str, current_user=Depends(get_current_user)):
    """Get order details and current status (for live tracking)."""
    db = get_db()
    try:
        doc = await db.orders.find_one({"_id": ObjectId(order_id)})
    except Exception:
        raise HTTPException(400, "Invalid order ID")

    if not doc:
        raise HTTPException(404, "Order not found")

    # Users can only view their own orders; admins can view all
    from app.models.models import UserRole
    if current_user.role == UserRole.USER and doc["user_id"] != str(current_user.id):
        raise HTTPException(403, "Access denied")

    payment_status = None
    if doc.get("payment_id"):
        pay = await db.payments.find_one({"razorpay_payment_id": doc["payment_id"]})
        if pay:
            payment_status = pay.get("status")

    return OrderStatusResponse(
        order_id=order_id,
        status=doc["status"],
        delivery_info=DeliveryInfo(**doc.get("delivery_info", {})),
        pricing=PricingBreakdown(**doc.get("pricing", {})),
        payment_status=payment_status,
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )


@router.patch("/{order_id}/status", response_model=MessageResponse)
async def update_order_status(
    order_id: str,
    body: UpdateOrderStatusRequest,
    current_user=Depends(require_any_admin),
):
    """
    Shop admin / super admin updates order status.
    Automatically sends a WebSocket notification to the user.
    """
    db = get_db()
    try:
        doc = await db.orders.find_one({"_id": ObjectId(order_id)})
    except Exception:
        raise HTTPException(400, "Invalid order ID")
    if not doc:
        raise HTTPException(404, "Order not found")

    await db.orders.update_one(
        {"_id": ObjectId(order_id)},
        {"$set": {"status": body.status, "updated_at": utcnow()}},
    )

    # Notify user via WebSocket
    from app.api.v1.endpoints.websocket import manager
    await manager.broadcast_to_user(doc["user_id"], {
        "event": "order_status_update",
        "order_id": order_id,
        "status": body.status,
        "note": body.note,
    })

    return {"message": f"Order status updated to '{body.status}'"}


@router.post("/{order_id}/cancel", response_model=MessageResponse)
async def cancel_order(order_id: str, current_user=Depends(get_current_user)):
    """Cancel an order (only if payment not yet made)."""
    db = get_db()
    doc = await db.orders.find_one({"_id": ObjectId(order_id), "user_id": str(current_user.id)})
    if not doc:
        raise HTTPException(404, "Order not found")

    if doc["status"] not in [OrderStatus.UPLOADED, OrderStatus.PROCESSING]:
        raise HTTPException(400, f"Cannot cancel an order in '{doc['status']}' status")

    await db.orders.update_one(
        {"_id": ObjectId(order_id)},
        {"$set": {"status": OrderStatus.CANCELLED, "updated_at": utcnow()}},
    )
    return {"message": "Order cancelled successfully"}


@router.get("/shop/{shop_id}", response_model=OrderListResponse)
async def list_shop_orders(
    shop_id: str,
    status: Optional[OrderStatus] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_user=Depends(require_any_admin),
):
    """List all orders for a shop (admin view)."""
    from app.middleware.auth import require_shop_ownership
    await require_shop_ownership(shop_id, current_user)

    db = get_db()
    query: dict = {"shop_id": shop_id}
    if status:
        query["status"] = status

    skip = (page - 1) * limit
    total = await db.orders.count_documents(query)
    cursor = db.orders.find(query).sort("created_at", -1).skip(skip).limit(limit)

    orders = []
    async for doc in cursor:
        orders.append(OrderStatusResponse(
            order_id=str(doc["_id"]),
            status=doc["status"],
            delivery_info=DeliveryInfo(**doc.get("delivery_info", {})),
            pricing=PricingBreakdown(**doc.get("pricing", {})),
            payment_status=None,
            created_at=doc["created_at"],
            updated_at=doc["updated_at"],
        ))

    return OrderListResponse(orders=orders, total=total, page=page, limit=limit)
