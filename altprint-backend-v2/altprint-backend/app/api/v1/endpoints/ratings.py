"""
Alt Print – Rating Endpoints
Users rate shops after order completion.
Ratings editable within 7 days.
"""

from fastapi import APIRouter, Depends, Query
from app.middleware.auth import get_current_user, require_any_admin
from app.models.models import UserModel
from app.services.rating_service import (
    create_rating, update_rating,
    get_shop_ratings, get_shop_rating_summary,
)
from app.schemas.new_schemas import (
    RatingCreateRequest, RatingUpdateRequest,
    RatingResponse, ShopRatingSummaryResponse, MessageResponse,
)

router = APIRouter(prefix="/api/v1/ratings", tags=["Ratings"])


@router.post("/", response_model=RatingResponse, status_code=201)
async def submit_rating(
    body: RatingCreateRequest,
    current_user: UserModel = Depends(get_current_user),
):
    """
    Submit a rating for a completed order.
    One rating per order. Editable within 7 days.

    Rates 4 aspects (each 1–5 stars):
    - Overall experience
    - Print quality
    - Speed
    - Service
    """
    rating = await create_rating(str(current_user.id), body)
    return RatingResponse(
        rating_id=str(rating.id),
        shop_id=rating.shop_id,
        order_id=rating.order_id,
        overall_rating=rating.overall_rating,
        print_quality_rating=rating.print_quality_rating,
        speed_rating=rating.speed_rating,
        service_rating=rating.service_rating,
        review=rating.review,
        is_edited=rating.is_edited,
        created_at=rating.created_at,
    )


@router.put("/{rating_id}", response_model=RatingResponse)
async def edit_rating(
    rating_id: str,
    body: RatingUpdateRequest,
    current_user: UserModel = Depends(get_current_user),
):
    """
    Edit your rating. Only allowed within 7 days of submission.
    You can update any or all fields.
    """
    rating = await update_rating(rating_id, str(current_user.id), body)
    return RatingResponse(
        rating_id=str(rating.id),
        shop_id=rating.shop_id,
        order_id=rating.order_id,
        overall_rating=rating.overall_rating,
        print_quality_rating=rating.print_quality_rating,
        speed_rating=rating.speed_rating,
        service_rating=rating.service_rating,
        review=rating.review,
        is_edited=rating.is_edited,
        created_at=rating.created_at,
    )


@router.get("/shop/{shop_id}", response_model=list[dict])
async def list_shop_ratings(
    shop_id: str,
    limit: int = Query(20, le=100),
    skip: int = Query(0),
):
    """
    Get public ratings for a shop. No auth required.
    Frontend shows these on the shop detail page.
    """
    return await get_shop_ratings(shop_id, limit=limit, skip=skip)


@router.get("/shop/{shop_id}/summary", response_model=ShopRatingSummaryResponse)
async def shop_rating_summary(shop_id: str):
    """
    Get aggregated rating summary for a shop.
    Returns average, total count, and breakdown (5★/4★/3★...).
    No auth required.
    """
    summary = await get_shop_rating_summary(shop_id)
    return ShopRatingSummaryResponse(
        shop_id=summary.shop_id,
        average_rating=summary.average_rating,
        total_ratings=summary.total_ratings,
        rating_breakdown=summary.rating_breakdown,
    )


@router.delete("/{rating_id}/hide", response_model=MessageResponse)
async def hide_rating(
    rating_id: str,
    actor: UserModel = Depends(require_any_admin),
):
    """Admin hides an inappropriate rating from public view."""
    from app.core.database import get_db
    from bson import ObjectId
    db = get_db()
    await db.ratings.update_one(
        {"_id": ObjectId(rating_id)},
        {"$set": {"is_visible": False}},
    )
    return {"message": "Rating hidden from public view."}
