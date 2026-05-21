"""
Alt Print – Geo Utility
Haversine distance calculation and delivery radius validation.
Used to reject orders placed outside the shop's delivery zone.
"""

import math
from fastapi import HTTPException


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate the great-circle distance between two points on Earth (in km).
    Uses the Haversine formula.

    Args:
        lat1, lon1: Coordinates of point 1 (shop)
        lat2, lon2: Coordinates of point 2 (user / delivery address)

    Returns:
        Distance in kilometres.
    """
    R = 6371.0  # Earth's radius in km

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


def validate_delivery_radius(
    shop_lat: float,
    shop_lng: float,
    user_lat: float,
    user_lng: float,
    radius_km: float,
) -> float:
    """
    Check whether the user's delivery location is within the shop's radius.
    Raises HTTP 400 if out of range.

    Returns:
        The actual distance in km (for delivery fee calculation).
    """
    distance = haversine_km(shop_lat, shop_lng, user_lat, user_lng)
    if distance > radius_km:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Delivery address is {distance:.1f} km from the shop. "
                f"Maximum delivery radius is {radius_km} km. "
                "Please choose pickup or use a closer address."
            ),
        )
    return distance


def is_within_radius(
    shop_lat: float,
    shop_lng: float,
    user_lat: float,
    user_lng: float,
    radius_km: float,
) -> tuple[bool, float]:
    """
    Non-raising version. Returns (is_within, distance_km).
    """
    distance = haversine_km(shop_lat, shop_lng, user_lat, user_lng)
    return distance <= radius_km, distance
