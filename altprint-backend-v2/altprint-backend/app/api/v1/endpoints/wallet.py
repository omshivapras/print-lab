"""
Alt Print – Wallet Endpoints
User wallet: check balance, view transaction history.
Admin: manually credit wallet (for support cases).
"""

from fastapi import APIRouter, Depends, Query
from app.middleware.auth import get_current_user, require_any_admin
from app.models.models import UserModel
from app.services.wallet_service import (
    get_or_create_wallet, get_transactions, credit_wallet,
)
from app.schemas.new_schemas import WalletResponse, WalletTransactionListResponse, MessageResponse

router = APIRouter(prefix="/api/v1/wallet", tags=["Wallet"])


@router.get("/", response_model=WalletResponse)
async def get_my_wallet(current_user: UserModel = Depends(get_current_user)):
    """Get current user's wallet balance."""
    wallet = await get_or_create_wallet(str(current_user.id))
    return WalletResponse(
        user_id=str(current_user.id),
        balance=wallet.balance,
        total_credited=wallet.total_credited,
        total_debited=wallet.total_debited,
        updated_at=wallet.updated_at,
    )


@router.get("/transactions", response_model=WalletTransactionListResponse)
async def get_my_transactions(
    limit: int = Query(20, le=100),
    skip: int = Query(0),
    current_user: UserModel = Depends(get_current_user),
):
    """Get paginated wallet transaction history."""
    wallet = await get_or_create_wallet(str(current_user.id))
    txs = await get_transactions(str(current_user.id), limit=limit, skip=skip)

    return WalletTransactionListResponse(
        transactions=[
            {
                "id": tx["_id"],
                "type": tx["type"],
                "amount": tx["amount"],
                "balance_after": tx["balance_after"],
                "description": tx["description"],
                "order_id": tx.get("order_id"),
                "created_at": tx["created_at"],
            }
            for tx in txs
        ],
        total=len(txs),
        current_balance=wallet.balance,
    )


@router.post("/admin/credit", response_model=MessageResponse)
async def admin_credit_wallet(
    user_id: str,
    amount: float,
    description: str = "Manual credit by admin",
    actor: UserModel = Depends(require_any_admin),
):
    """Admin manually credits wallet (for support/refund cases)."""
    wallet = await credit_wallet(
        user_id=user_id,
        amount=amount,
        description=description,
    )
    return {
        "message": f"₹{amount} credited to user's wallet. New balance: ₹{wallet.balance}"
    }
