"""
Alt Print – Rating Service
Users rate shops after order delivery.
Ratings are editable within 7 days.
Shop gets aggregated average rating.
"""

from datetime import timedelta
from typing import Optional
from fastapi import HTTPException
from bson import ObjectId

from app.core.database import get_db
from app.models.new_models import RatingModel, ShopRatingSummaryModel, utcnow
from app.schemas.new_schemas import RatingCreateRequest, RatingUpdateRequest


async def create_rating(user_id: str, body: RatingCreateRequest) -> RatingModel:
    """
    User creates a rating for a completed order.
    One rating per order allowed.
    """
    db = get_db()

    # Check order exists and belongs to user
    try:
        order_doc = await db.orders.find_one({"_id": ObjectId(body.order_id)})
    except Exception:
        raise HTTPException(400, "Invalid order ID")

    if not order_doc:
        raise HTTPException(404, "Order not found")
    if order_doc["user_id"] != user_id:
        raise HTTPException(403, "You can only rate your own orders")
    if order_doc["status"] not in ["delivered", "ready"]:
        raise HTTPException(400, "You can only rate completed orders")

    # Check no duplicate rating for same order
    existing = await db.ratings.find_one({
        "user_id": user_id,
        "order_id": body.order_id,
    })
    if existing:
        raise HTTPException(400, "You have already rated this order. Use edit to update.")

    rating = RatingModel(
        user_id=user_id,
        shop_id=body.shop_id,
        order_id=body.order_id,
        overall_rating=body.overall_rating,
        print_quality_rating=body.print_quality_rating,
        speed_rating=body.speed_rating,
        service_rating=body.service_rating,
        review=body.review,
    )

    result = await db.ratings.insert_one(
        rating.dict(by_alias=True, exclude_none=True)
    )
    rating.id = result.inserted_id

    # Update shop aggregate rating
    await _update_shop_rating_summary(body.shop_id)

    return rating


async def update_rating(
    rating_id: str,
    user_id: str,
    body: RatingUpdateRequest,
) -> RatingModel:
    """
    User edits their rating. Only allowed within 7 days of creation.
    """
    db = get_db()
    doc = await db.ratings.find_one({"_id": ObjectId(rating_id)})
    if not doc:
        raise HTTPException(404, "Rating not found")

    rating = RatingModel(**doc)

    if rating.user_id != user_id:
        raise HTTPException(403, "You can only edit your own ratings")

    # Check 7-day edit window
    days_since = (utcnow() - rating.created_at).days
    if days_since > 7:
        raise HTTPException(400, "Ratings can only be edited within 7 days of creation")

    patch: dict = {"is_edited": True, "edited_at": utcnow()}
    if body.overall_rating is not None:
        patch["overall_rating"] = body.overall_rating
    if body.print_quality_rating is not None:
        patch["print_quality_rating"] = body.print_quality_rating
    if body.speed_rating is not None:
        patch["speed_rating"] = body.speed_rating
    if body.service_rating is not None:
        patch["service_rating"] = body.service_rating
    if body.review is not None:
        patch["review"] = body.review

    await db.ratings.update_one({"_id": ObjectId(rating_id)}, {"$set": patch})

    # Recalculate shop rating
    await _update_shop_rating_summary(rating.shop_id)

    updated = await db.ratings.find_one({"_id": ObjectId(rating_id)})
    return RatingModel(**updated)


async def get_shop_ratings(
    shop_id: str,
    limit: int = 20,
    skip: int = 0,
) -> list[dict]:
    """Get public ratings for a shop (visible ones only)."""
    db = get_db()
    cursor = db.ratings.find(
        {"shop_id": shop_id, "is_visible": True}
    ).sort("created_at", -1).skip(skip).limit(limit)

    ratings = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        # Don't expose user_id in public listing
        doc.pop("user_id", None)
        ratings.append(doc)
    return ratings


async def get_shop_rating_summary(shop_id: str) -> ShopRatingSummaryModel:
    """Get aggregated rating summary for a shop."""
    db = get_db()
    doc = await db.shop_ratings.find_one({"shop_id": shop_id})
    if not doc:
        return ShopRatingSummaryModel(shop_id=shop_id)
    return ShopRatingSummaryModel(**doc)


async def _update_shop_rating_summary(shop_id: str) -> None:
    """
    Recalculate and store shop's aggregated rating.
    Called after every new/edited rating.
    """
    db = get_db()

    # Aggregate all visible ratings for this shop
    pipeline = [
        {"$match": {"shop_id": shop_id, "is_visible": True}},
        {
            "$group": {
                "_id": "$shop_id",
                "average": {"$avg": "$overall_rating"},
                "total": {"$sum": 1},
                "r5": {"$sum": {"$cond": [{"$gte": ["$overall_rating", 4.5]}, 1, 0]}},
                "r4": {"$sum": {"$cond": [{"$and": [{"$gte": ["$overall_rating", 3.5]}, {"$lt": ["$overall_rating", 4.5]}]}, 1, 0]}},
                "r3": {"$sum": {"$cond": [{"$and": [{"$gte": ["$overall_rating", 2.5]}, {"$lt": ["$overall_rating", 3.5]}]}, 1, 0]}},
                "r2": {"$sum": {"$cond": [{"$and": [{"$gte": ["$overall_rating", 1.5]}, {"$lt": ["$overall_rating", 2.5]}]}, 1, 0]}},
                "r1": {"$sum": {"$cond": [{"$lt": ["$overall_rating", 1.5]}, 1, 0]}},
            }
        }
    ]

    result = await db.ratings.aggregate(pipeline).to_list(1)

    if result:
        r = result[0]
        summary = {
            "shop_id": shop_id,
            "average_rating": round(r["average"], 2),
            "total_ratings": r["total"],
            "rating_breakdown": {
                "5": r["r5"], "4": r["r4"], "3": r["r3"],
                "2": r["r2"], "1": r["r1"],
            },
            "updated_at": utcnow(),
        }
    else:
        summary = {
            "shop_id": shop_id,
            "average_rating": 0.0,
            "total_ratings": 0,
            "rating_breakdown": {"5": 0, "4": 0, "3": 0, "2": 0, "1": 0},
            "updated_at": utcnow(),
        }

    await db.shop_ratings.update_one(
        {"shop_id": shop_id},
        {"$set": summary},
        upsert=True,
    )

    # Also update the shop_configs collection average rating
    await db.shop_configs.update_one(
        {"shop_id": shop_id},
        {"$set": {"average_rating": summary["average_rating"]}},
    )
