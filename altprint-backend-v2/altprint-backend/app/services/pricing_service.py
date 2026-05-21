"""
Alt Print – Dynamic Pricing Engine
Calculates order price based on shop's pricing config, file customization,
page count, delivery type, and distance. Admin-modifiable at runtime.
"""

from fastapi import HTTPException
from app.core.database import get_db
from app.models.models import (
    PricingConfigModel, FileCustomization,
    PrintType, PrintSide, PaperSize, DeliveryType,
)
from app.schemas.schemas import FilePriceDetail, PriceCalculateResponse


async def get_pricing_config(shop_id: str) -> PricingConfigModel:
    """Load pricing config for a shop. Falls back to defaults if not set."""
    db = get_db()
    doc = await db.pricing_configs.find_one({"shop_id": shop_id})
    if doc:
        return PricingConfigModel(**doc)
    # Return default pricing if shop hasn't configured yet
    return PricingConfigModel(shop_id=shop_id)


async def update_pricing_config(shop_id: str, updates: dict, actor_id: str) -> PricingConfigModel:
    """Admin updates pricing config for a shop."""
    from app.models.models import utcnow
    db = get_db()
    updates["updated_at"] = utcnow()
    await db.pricing_configs.update_one(
        {"shop_id": shop_id},
        {"$set": updates, "$setOnInsert": {"shop_id": shop_id}},
        upsert=True,
    )
    return await get_pricing_config(shop_id)


def calculate_file_price(
    page_count: int,
    customization: FileCustomization,
    config: PricingConfigModel,
) -> tuple[float, FilePriceDetail]:
    """
    Calculate price for a single file.

    Pricing logic:
    1. Base price = pages × price_per_page (BW or Color)
    2. Paper size multiplier (A3 = 2x)
    3. Double-side discount (10% off)
    4. Colored sheet surcharge
    5. Copies multiplier
    6. Spiral binding flat fee

    Returns: (file_total, FilePriceDetail)
    """
    # 1. Base per-page rate
    if customization.print_type == PrintType.COLOR:
        per_page = config.color_per_page
    else:
        per_page = config.bw_per_page

    # 2. Paper size multiplier
    paper_multiplier = config.a3_multiplier if customization.paper_size == PaperSize.A3 else 1.0

    # 3. Base price for all pages
    base_price = page_count * per_page * paper_multiplier

    # 4. Double-side discount
    if customization.print_side == PrintSide.DOUBLE:
        base_price *= (1 - config.double_side_discount)

    # 5. Colored sheet surcharge (extra per page)
    colored_extra = (page_count * config.colored_sheet_extra) if customization.colored_sheet else 0.0

    # 6. Copies
    subtotal_per_copy = base_price + colored_extra
    total_before_binding = subtotal_per_copy * customization.copies

    # 7. Spiral binding (flat fee, once per file regardless of copies)
    binding_cost = config.spiral_binding_cost if customization.spiral_binding else 0.0

    file_total = round(total_before_binding + binding_cost, 2)

    detail = FilePriceDetail(
        file_index=0,  # caller sets this
        page_count=page_count,
        print_type=customization.print_type.value,
        copies=customization.copies,
        base_price=round(base_price * customization.copies, 2),
        extras=round((colored_extra * customization.copies) + binding_cost, 2),
        file_total=file_total,
    )
    return file_total, detail


def calculate_delivery_fee(
    distance_km: float,
    delivery_type: DeliveryType,
    config: PricingConfigModel,
) -> float:
    """
    Calculate delivery fee based on distance.
    Pickup = free. Home delivery = base fee + per-km charge beyond 1km.
    """
    if delivery_type == DeliveryType.PICKUP:
        return 0.0
    if distance_km <= 1.0:
        return config.delivery_base_fee
    extra_km = distance_km - 1.0
    return round(config.delivery_base_fee + (extra_km * config.delivery_per_km), 2)


async def calculate_order_price(
    shop_id: str,
    files_customization: list[FileCustomization],
    page_counts: list[int],
    delivery_type: DeliveryType,
    delivery_distance_km: float = 0.0,
) -> PriceCalculateResponse:
    """
    Full order price calculation.
    Returns subtotal, tax, delivery fee, and grand total.
    """
    if len(files_customization) != len(page_counts):
        raise HTTPException(400, "files and page_counts length mismatch")

    config = await get_pricing_config(shop_id)
    file_details: list[FilePriceDetail] = []
    subtotal = 0.0

    for i, (customization, pages) in enumerate(zip(files_customization, page_counts)):
        file_total, detail = calculate_file_price(pages, customization, config)
        detail.file_index = i
        file_details.append(detail)
        subtotal += file_total

    subtotal = round(subtotal, 2)
    delivery_fee = calculate_delivery_fee(delivery_distance_km, delivery_type, config)
    tax = round(subtotal * config.tax_rate, 2)
    total = round(subtotal + tax + delivery_fee, 2)

    return PriceCalculateResponse(
        file_details=file_details,
        subtotal=subtotal,
        tax=tax,
        delivery_fee=delivery_fee,
        total=total,
        tax_rate=config.tax_rate,
    )
