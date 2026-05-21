"""
Alt Print – Wallet Service
Handles user wallet: balance, credit on refund, debit on payment,
transaction history. Atomic operations to prevent race conditions.
"""

from fastapi import HTTPException
from bson import ObjectId
from app.core.database import get_db
from app.models.new_models import (
    WalletModel, WalletTransactionModel,
    WalletTxType, utcnow,
)


async def get_or_create_wallet(user_id: str) -> WalletModel:
    """Get wallet for user, create if doesn't exist."""
    db = get_db()
    doc = await db.wallets.find_one({"user_id": user_id})
    if doc:
        return WalletModel(**doc)

    # Create new wallet with 0 balance
    wallet = WalletModel(user_id=user_id)
    await db.wallets.insert_one(wallet.dict(by_alias=True, exclude_none=True))
    return wallet


async def get_balance(user_id: str) -> float:
    """Get current wallet balance."""
    wallet = await get_or_create_wallet(user_id)
    return wallet.balance


async def credit_wallet(
    user_id: str,
    amount: float,
    description: str,
    order_id: Optional[str] = None,
    reference_id: Optional[str] = None,
) -> WalletModel:
    """
    Credit money to wallet (refund, cashback, etc.).
    Uses atomic $inc to prevent race conditions.
    """
    if amount <= 0:
        raise HTTPException(400, "Credit amount must be positive")

    db = get_db()
    now = utcnow()

    # Atomically update balance
    result = await db.wallets.find_one_and_update(
        {"user_id": user_id},
        {
            "$inc": {
                "balance": amount,
                "total_credited": amount,
            },
            "$set": {"updated_at": now},
        },
        upsert=True,
        return_document=True,
    )

    wallet = WalletModel(**result)

    # Record transaction
    tx = WalletTransactionModel(
        user_id=user_id,
        type=WalletTxType.CREDIT,
        amount=amount,
        balance_after=wallet.balance,
        description=description,
        order_id=order_id,
        reference_id=reference_id,
        created_at=now,
    )
    await db.wallet_transactions.insert_one(
        tx.dict(by_alias=True, exclude_none=True)
    )

    return wallet


async def debit_wallet(
    user_id: str,
    amount: float,
    description: str,
    order_id: Optional[str] = None,
) -> WalletModel:
    """
    Debit money from wallet for payment.
    Checks sufficient balance before debiting.
    """
    if amount <= 0:
        raise HTTPException(400, "Debit amount must be positive")

    db = get_db()
    wallet = await get_or_create_wallet(user_id)

    if wallet.balance < amount:
        raise HTTPException(
            400,
            f"Insufficient wallet balance. "
            f"Available: ₹{wallet.balance:.2f}, Required: ₹{amount:.2f}"
        )

    now = utcnow()

    result = await db.wallets.find_one_and_update(
        {"user_id": user_id, "balance": {"$gte": amount}},
        {
            "$inc": {
                "balance": -amount,
                "total_debited": amount,
            },
            "$set": {"updated_at": now},
        },
        return_document=True,
    )

    if not result:
        raise HTTPException(400, "Insufficient balance or concurrent transaction conflict")

    wallet = WalletModel(**result)

    # Record transaction
    tx = WalletTransactionModel(
        user_id=user_id,
        type=WalletTxType.DEBIT,
        amount=amount,
        balance_after=wallet.balance,
        description=description,
        order_id=order_id,
        created_at=now,
    )
    await db.wallet_transactions.insert_one(
        tx.dict(by_alias=True, exclude_none=True)
    )

    return wallet


async def get_transactions(
    user_id: str,
    limit: int = 20,
    skip: int = 0,
) -> list[dict]:
    """Get paginated wallet transaction history."""
    db = get_db()
    cursor = db.wallet_transactions.find(
        {"user_id": user_id}
    ).sort("created_at", -1).skip(skip).limit(limit)

    txs = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        txs.append(doc)
    return txs


# Add Optional import
from typing import Optional
