"""
Alt Print – Razorpay Payment Service
Handles order creation, payment verification, and webhook processing.
Supports UPI / QR payments (standard Razorpay flow).
"""

import hashlib
import hmac
import razorpay
from fastapi import HTTPException

from app.config.settings import get_settings
from app.core.database import get_db
from app.models.models import PaymentModel, PaymentStatus, OrderStatus, utcnow

settings = get_settings()


def _get_client() -> razorpay.Client:
    return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))


async def create_razorpay_order(order_id: str, amount_inr: float, user_id: str) -> dict:
    """
    Create a Razorpay order for payment.

    Args:
        order_id:   Alt Print internal order ID
        amount_inr: Amount in Indian Rupees
        user_id:    User initiating payment

    Returns:
        {razorpay_order_id, razorpay_key_id, amount (paise), currency, order_id}
    """
    client = _get_client()
    amount_paise = int(amount_inr * 100)  # Razorpay works in paise

    try:
        rzp_order = client.order.create({
            "amount": amount_paise,
            "currency": "INR",
            "receipt": order_id,
            "notes": {
                "altprint_order_id": order_id,
                "user_id": user_id,
            },
            "payment_capture": 1,  # auto-capture on payment
        })
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Razorpay order creation failed: {str(e)}")

    # Save payment record in DB
    db = get_db()
    payment = PaymentModel(
        order_id=order_id,
        user_id=user_id,
        razorpay_order_id=rzp_order["id"],
        amount=amount_inr,
        currency="INR",
        status=PaymentStatus.PENDING,
    )
    await db.payments.insert_one(payment.dict(by_alias=True, exclude_none=True))

    # Link razorpay_order_id to the Alt Print order
    await db.orders.update_one(
        {"_id": __import__("bson").ObjectId(order_id)},
        {"$set": {"razorpay_order_id": rzp_order["id"], "updated_at": utcnow()}},
    )

    return {
        "razorpay_order_id": rzp_order["id"],
        "razorpay_key_id": settings.RAZORPAY_KEY_ID,
        "amount": amount_paise,
        "currency": "INR",
        "order_id": order_id,
    }


async def verify_payment(
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str,
    order_id: str,
) -> bool:
    """
    Verify Razorpay payment signature (HMAC-SHA256).
    On success, updates payment and order status in DB.
    Returns True if valid, raises HTTP 400 on invalid signature.
    """
    # Signature verification
    expected_signature = hmac.new(
        settings.RAZORPAY_KEY_SECRET.encode(),
        f"{razorpay_order_id}|{razorpay_payment_id}".encode(),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected_signature, razorpay_signature):
        raise HTTPException(status_code=400, detail="Invalid payment signature. Possible tamper attempt.")

    db = get_db()
    now = utcnow()

    # Fetch payment method details from Razorpay
    method = None
    try:
        client = _get_client()
        payment_details = client.payment.fetch(razorpay_payment_id)
        method = payment_details.get("method")
    except Exception:
        pass  # method is optional info

    # Update payment record
    await db.payments.update_one(
        {"razorpay_order_id": razorpay_order_id},
        {
            "$set": {
                "razorpay_payment_id": razorpay_payment_id,
                "razorpay_signature": razorpay_signature,
                "status": PaymentStatus.PAID,
                "method": method,
                "updated_at": now,
            }
        },
    )

    # Advance order to processing
    from bson import ObjectId
    await db.orders.update_one(
        {"_id": ObjectId(order_id)},
        {
            "$set": {
                "status": OrderStatus.PROCESSING,
                "payment_id": razorpay_payment_id,
                "updated_at": now,
            }
        },
    )

    return True


async def handle_razorpay_webhook(payload: bytes, signature: str) -> dict:
    """
    Verify and process Razorpay webhook events.
    Webhook secret is used for verification (separate from API secret).
    """
    # Verify webhook signature
    expected = hmac.new(
        settings.RAZORPAY_WEBHOOK_SECRET.encode(),
        payload,
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=400, detail="Invalid webhook signature")

    import json
    event = json.loads(payload)
    event_type = event.get("event")

    db = get_db()

    if event_type == "payment.captured":
        payment_entity = event["payload"]["payment"]["entity"]
        rzp_order_id = payment_entity.get("order_id")
        rzp_payment_id = payment_entity.get("id")
        method = payment_entity.get("method")

        await db.payments.update_one(
            {"razorpay_order_id": rzp_order_id},
            {"$set": {"status": PaymentStatus.PAID, "razorpay_payment_id": rzp_payment_id,
                      "method": method, "updated_at": utcnow()}},
        )
        # Also update the order
        order = await db.orders.find_one({"razorpay_order_id": rzp_order_id})
        if order and order.get("status") == "uploaded":
            await db.orders.update_one(
                {"razorpay_order_id": rzp_order_id},
                {"$set": {"status": OrderStatus.PROCESSING, "updated_at": utcnow()}},
            )

    elif event_type == "payment.failed":
        payment_entity = event["payload"]["payment"]["entity"]
        rzp_order_id = payment_entity.get("order_id")
        await db.payments.update_one(
            {"razorpay_order_id": rzp_order_id},
            {"$set": {"status": PaymentStatus.FAILED, "updated_at": utcnow()}},
        )

    elif event_type == "refund.created":
        rzp_payment_id = event["payload"]["refund"]["entity"].get("payment_id")
        await db.payments.update_one(
            {"razorpay_payment_id": rzp_payment_id},
            {"$set": {"status": PaymentStatus.REFUNDED, "updated_at": utcnow()}},
        )

    return {"status": "processed", "event": event_type}
