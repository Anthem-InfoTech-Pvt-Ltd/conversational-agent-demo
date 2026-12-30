"""Single source of truth for multi-currency detection and formatting.

Rule:
- Inside India  -> INR (₹)
- Outside India -> USD ($)

Uses geocoded country_code / India lat-lng bounding box when available, with a
fast keyword fallback for offline tests and before geocoding runs.
"""

from __future__ import annotations

import re

# Approximate geographic bounding box of India (generous to avoid false USD on border towns).
_INDIA_LAT_MIN, _INDIA_LAT_MAX = 6.0, 37.5
_INDIA_LNG_MIN, _INDIA_LNG_MAX = 68.0, 97.5

# Fast keyword hints for locations clearly outside India (including no-space variants like "newyork").
_OUTSIDE_INDIA_TOKENS = (
    # USA
    "new york", "newyork", "nyc", "manhattan", "brooklyn", "queens", "bronx", "staten island",
    "jfk", "laguardia", "lga", "newark", "ewr", "jersey city", "new jersey", "hoboken",
    "boston", "logan airport", "philadelphia", "philly", "washington", "dc",
    "albany", "buffalo", "niagara",
    "los angeles", "san francisco", "chicago", "miami", "seattle", "austin",
    "dallas", "houston", "atlanta", "denver", "orlando", "las vegas", "usa", "united states",
    # Other common international hubs
    "london", "manchester", "heathrow", "gatwick", "uk", "united kingdom", "england",
    "dubai", "abu dhabi", "sharjah", "uae", "doha", "qatar", "riyadh",
    "singapore", "bangkok", "tokyo", "paris", "berlin", "frankfurt", "amsterdam",
    "toronto", "vancouver", "montreal", "canada", "sydney", "melbourne", "australia",
)

_OUTSIDE_INDIA_STATES = {
    "new york", "new jersey", "massachusetts", "pennsylvania",
    "district of columbia", "california", "texas", "florida",
    "illinois", "washington", "georgia", "colorado", "nevada",
}

_OUTSIDE_INDIA_RE = re.compile(
    r"(?<!\w)(" + "|".join(re.escape(tok) for tok in sorted(_OUTSIDE_INDIA_TOKENS, key=len, reverse=True)) + r")(?!\w)",
    re.IGNORECASE,
)

# Realistic USD cab rates (base fare, per km, minimum fare).
_USD_RATES: dict[str, tuple[float, float, float]] = {
    "auto": (6.0, 0.90, 10.0),
    "mini": (8.0, 1.10, 12.0),
    "sedan": (12.0, 1.35, 18.0),
    "suv": (18.0, 1.85, 25.0),
}
_USD_AIRPORT_SURCHARGE = 10.0


def is_in_india_coords(lat: float | None, lng: float | None) -> bool:
    """True if (lat, lng) falls inside India's bounding box."""
    if lat is None or lng is None:
        return True
    return (_INDIA_LAT_MIN <= float(lat) <= _INDIA_LAT_MAX) and (_INDIA_LNG_MIN <= float(lng) <= _INDIA_LNG_MAX)


def is_outside_india(
    city: str | None = None,
    state: str | None = None,
    *,
    drop: str | None = None,
    coords: tuple[float, float] | None = None,
    country_code: str | None = None,
) -> bool:
    """True when the trip is outside India (geocoded country_code, coords, or text hints)."""
    if country_code:
        return country_code.strip().lower() != "in"
    if coords is not None:
        if not is_in_india_coords(coords[0], coords[1]):
            return True
    st = (state or "").strip().lower()
    if st in _OUTSIDE_INDIA_STATES:
        return True
    for raw in (city, drop):
        text = (raw or "").strip().lower()
        if not text:
            continue
        # Handle hyphenated/camel-cased names like "NewYork-Presbyterian".
        if _OUTSIDE_INDIA_RE.search(text.replace("-", " ").replace(",", " ")):
            return True
    return False


# Backward-compatible alias used by older callers.
is_us_location = is_outside_india


def currency_for_city(
    city: str | None = None,
    state: str | None = None,
    *,
    drop: str | None = None,
    coords: tuple[float, float] | None = None,
    country_code: str | None = None,
) -> dict[str, str]:
    """Return currency metadata dict for a trip (outside India -> USD / $, India -> INR / ₹)."""
    if is_outside_india(city, state, drop=drop, coords=coords, country_code=country_code):
        return {"code": "USD", "symbol": "$", "label": "dollars"}
    return {"code": "INR", "symbol": "₹", "label": "rupees"}


def usd_fare(vehicle_kind: str, distance_km: float, *, is_airport: bool = False) -> dict[str, float]:
    """Calculate a realistic USD fare breakdown for a trip outside India."""
    kind = (vehicle_kind or "sedan").strip().lower()
    base, per_km, min_fare = _USD_RATES.get(kind, _USD_RATES["sedan"])
    dist_charge = round(max(0.0, float(distance_km)) * per_km, 2)
    airport = _USD_AIRPORT_SURCHARGE if is_airport else 0.0
    subtotal = base + dist_charge + airport
    tax = round(subtotal * 0.08, 2)
    total = round(max(min_fare, subtotal + tax))
    return {
        "base_fare": base,
        "per_km_rate": per_km,
        "min_fare": min_fare,
        "additional_charges": airport,
        "tax_amount": tax,
        "total": float(total),
    }


def format_money(amount: float | int, currency_code: str = "INR") -> str:
    """Format an amount with the right symbol (₹ for INR, $ for USD)."""
    val = round(float(amount or 0))
    if (currency_code or "INR").upper() == "USD":
        return f"${val:,}"
    return f"₹{val}"


def apply_currency_symbol(text: str | None, currency_code: str | None) -> str | None:
    """Swap ₹ -> $ in rendered replies when the active currency is USD."""
    if not text or (currency_code or "INR").upper() != "USD":
        return text
    return text.replace("₹", "$").replace("INR ", "USD ")
