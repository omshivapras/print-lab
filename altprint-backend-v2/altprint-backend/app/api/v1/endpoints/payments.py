"""
Alt Print – Payment Endpoints
Razorpay order creation, payment verification, webhook processing.
Supports UPI / QR / card payments via Razorpay.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Header
from bson import ObjectId
from typing import Optional

from app.core.database import get_db
from app.middleware.auth import get_current_user
from app.models.models import UserRole, utcnow
from app.schemas.schemas import (
    CreatePaymentRequest, CreatePaymentResponse,
    VerifyPaymentRequest, PaymentResponse, MessageResponse,
)
from app.services.payment_service import (
    create_razorpay_order, verify_payment, handle_razorpay_webhook,
)

router = APIRouter(prefix="/api/v1/payments", tags=["Payments"])


@router.post("/create", response_model=CreatePaymentResponse)
async def create_payment(body: CreatePaymentRequest, current_user=Depends(get_current_user)):
    """
    Create a Razorpay payment order for an Alt Print order.

    Returns Razorpay order details which the React Native app passes to
    the Razorpay SDK to launch the UPI/card payment sheet.
    """
    db = get_db()

    try:
        order_doc = await db.orders.find_one({"_id": ObjectId(body.order_id)})
    except Exception:
        raise HTTPException(400, "Invalid order ID")

    if not order_doc:
        raise HTTPException(404, "Order not found")

    if order_doc["user_id"] != str(current_user.id):
        raise HTTPException(403, "Access denied")

    # Check if already paid
    if order_doc.get("payment_id"):
        raise HTTPException(400, "Order is already paid")

    amount = order_doc["pricing"]["total"]
    result = await create_razorpay_order(
        order_id=body.order_id,
        amount_inr=amount,
        user_id=str(current_user.id),
    )

    return CreatePaymentResponse(**result)


@router.post("/verify", response_model=MessageResponse)
async def verify_payment_endpoint(
    body: VerifyPaymentRequest,
    current_user=Depends(get_current_user),
):
    """
    Verify Razorpay payment signature after successful payment.
    Called by the React Native app after the Razorpay SDK callback.

    On success:
    - Payment status updated to PAID
    - Order status advanced to PROCESSING
    """
    await verify_payment(
        razorpay_order_id=body.razorpay_order_id,
        razorpay_payment_id=body.razorpay_payment_id,
        razorpay_signature=body.razorpay_signature,
        order_id=body.order_id,
    )

    # Send real-time WebSocket notification
    db = get_db()
    order_doc = await db.orders.find_one({"_id": ObjectId(body.order_id)})
    if order_doc:
        from app.api.v1.endpoints.websocket import manager
        await manager.broadcast_to_user(order_doc["user_id"], {
            "event": "payment_success",
            "order_id": body.order_id,
            "payment_id": body.razorpay_payment_id,
        })

    return {"message": "Payment verified successfully. Your order is now being processed."}


@router.post("/webhook", include_in_schema=False)
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: Optional[str] = Header(None),
):
    """
    Razorpay webhook endpoint (configure in Razorpay dashboard).
    Handles: payment.captured, payment.failed, refund.created
    This endpoint is unauthenticated but verified via HMAC signature.
    """
    if not x_razorpay_signature:
        raise HTTPException(400, "Missing webhook signature")

    payload = await request.body()
    result = await handle_razorpay_webhook(payload, x_razorpay_signature)
    return result


@router.get("/order/{order_id}", response_model=PaymentResponse)
async def get_payment_details(order_id: str, current_user=Depends(get_current_user)):
    """Get payment details for an order."""
    db = get_db()

    # Verify order ownership
    order_doc = await db.orders.find_one({"_id": ObjectId(order_id)})
    if not order_doc:
        raise HTTPException(404, "Order not found")

    if order_doc["user_id"] != str(current_user.id) and current_user.role == UserRole.USER:
        raise HTTPException(403, "Access denied")

    pay_doc = await db.payments.find_one({"order_id": order_id})
    if not pay_doc:
        raise HTTPException(404, "No payment found for this order")

    return PaymentResponse(
        payment_id=str(pay_doc["_id"]),
        order_id=order_id,
        status=pay_doc["status"],
        amount=pay_doc["amount"],
        method=pay_doc.get("method"),
        created_at=pay_doc["created_at"],
    )


@router.get("/my-payments", response_model=list[PaymentResponse])
async def list_my_payments(current_user=Depends(get_current_user)):
    """List all payment records for the current user."""
    db = get_db()
    cursor = db.payments.find({"user_id": str(current_user.id)}).sort("created_at", -1).limit(20)
    payments = []
    async for doc in cursor:
        payments.append(PaymentResponse(
            payment_id=str(doc["_id"]),
            order_id=doc["order_id"],
            status=doc["status"],
            amount=doc["amount"],
            method=doc.get("method"),
            created_at=doc["created_at"],
        ))
    return payments
