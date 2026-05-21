"""
Alt Print – Auth Endpoints
Register, login, refresh tokens, logout, profile.
Supports both email and phone number lookup.
"""

from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Depends, Request
from bson import ObjectId

from app.core.database import get_db
from app.models.models import UserModel, UserRole, utcnow
from app.middleware.auth import (
    hash_password, verify_password,
    create_access_token, create_refresh_token, decode_token,
    get_current_user,
)
from app.schemas.schemas import (
    UserRegisterRequest, UserLoginRequest, TokenResponse,
    RefreshTokenRequest, UserProfileResponse, MessageResponse,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


@router.post("/register", response_model=TokenResponse, status_code=201)
async def register(body: UserRegisterRequest):
    """Register a new user account."""
    db = get_db()

    # Check duplicate email / phone
    if await db.users.find_one({"email": body.email}):
        raise HTTPException(400, "Email already registered")
    if await db.users.find_one({"phone_number": body.phone_number}):
        raise HTTPException(400, "Phone number already registered")

    user = UserModel(
        full_name=body.full_name,
        email=body.email,
        phone_number=body.phone_number,
        hashed_password=hash_password(body.password),
        address=body.address,
        latitude=body.latitude,
        longitude=body.longitude,
        role=UserRole.USER,
    )
    result = await db.users.insert_one(user.dict(by_alias=True, exclude_none=True))
    user_id = str(result.inserted_id)

    access_token = create_access_token({"sub": user_id, "role": user.role})
    refresh_token = create_refresh_token({"sub": user_id})

    # Store refresh token
    await db.users.update_one(
        {"_id": result.inserted_id},
        {"$push": {"refresh_tokens": refresh_token}},
    )

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        role=user.role,
        user_id=user_id,
    )


@router.post("/login", response_model=TokenResponse)
async def login(body: UserLoginRequest):
    """Login with email + password."""
    db = get_db()

    # Support email or phone lookup
    user_doc = await db.users.find_one({"email": body.email})
    if not user_doc:
        user_doc = await db.users.find_one({"phone_number": body.email})

    if not user_doc or not verify_password(body.password, user_doc["hashed_password"]):
        raise HTTPException(401, "Invalid credentials")

    user = UserModel(**user_doc)
    if not user.is_active:
        raise HTTPException(403, "Account is disabled")

    user_id = str(user.id)
    access_token = create_access_token({"sub": user_id, "role": user.role})
    refresh_token = create_refresh_token({"sub": user_id})

    # Keep max 5 refresh tokens per user
    tokens = user.refresh_tokens[-4:] + [refresh_token]
    await db.users.update_one(
        {"_id": user.id},
        {"$set": {"refresh_tokens": tokens, "updated_at": utcnow()}},
    )

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        role=user.role,
        user_id=user_id,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh(body: RefreshTokenRequest):
    """Get a new access token using a refresh token."""
    payload = decode_token(body.refresh_token)
    if payload.get("type") != "refresh":
        raise HTTPException(401, "Invalid refresh token")

    user_id = payload.get("sub", "")
    db = get_db()
    user_doc = await db.users.find_one({"_id": ObjectId(user_id)})
    if not user_doc:
        raise HTTPException(401, "User not found")

    user = UserModel(**user_doc)
    if body.refresh_token not in user.refresh_tokens:
        raise HTTPException(401, "Refresh token revoked or invalid")

    new_access_token = create_access_token({"sub": user_id, "role": user.role})
    new_refresh_token = create_refresh_token({"sub": user_id})

    # Rotate refresh token
    tokens = [t for t in user.refresh_tokens if t != body.refresh_token]
    tokens.append(new_refresh_token)
    await db.users.update_one(
        {"_id": ObjectId(user_id)},
        {"$set": {"refresh_tokens": tokens[-5:], "updated_at": utcnow()}},
    )

    return TokenResponse(
        access_token=new_access_token,
        refresh_token=new_refresh_token,
        role=user.role,
        user_id=user_id,
    )


@router.post("/logout", response_model=MessageResponse)
async def logout(body: RefreshTokenRequest, current_user: UserModel = Depends(get_current_user)):
    """Invalidate a refresh token (logout from one device)."""
    db = get_db()
    await db.users.update_one(
        {"_id": current_user.id},
        {"$pull": {"refresh_tokens": body.refresh_token}},
    )
    return {"message": "Logged out successfully"}


@router.post("/logout-all", response_model=MessageResponse)
async def logout_all(current_user: UserModel = Depends(get_current_user)):
    """Invalidate all refresh tokens (logout from all devices)."""
    db = get_db()
    await db.users.update_one(
        {"_id": current_user.id},
        {"$set": {"refresh_tokens": [], "updated_at": utcnow()}},
    )
    return {"message": "Logged out from all devices"}


@router.get("/me", response_model=UserProfileResponse)
async def get_profile(current_user: UserModel = Depends(get_current_user)):
    """Get current user profile."""
    return UserProfileResponse(
        id=str(current_user.id),
        full_name=current_user.full_name,
        email=current_user.email,
        phone_number=current_user.phone_number,
        address=current_user.address,
        latitude=current_user.latitude,
        longitude=current_user.longitude,
        role=current_user.role,
        shop_id=current_user.shop_id,
        created_at=current_user.created_at,
    )


@router.put("/me", response_model=MessageResponse)
async def update_profile(updates: dict, current_user: UserModel = Depends(get_current_user)):
    """Update user profile fields (address, latitude, longitude, full_name)."""
    allowed = {"full_name", "address", "latitude", "longitude"}
    patch = {k: v for k, v in updates.items() if k in allowed}
    if not patch:
        raise HTTPException(400, "No valid fields to update")
    patch["updated_at"] = utcnow()
    db = get_db()
    await db.users.update_one({"_id": current_user.id}, {"$set": patch})
    return {"message": "Profile updated successfully"}
