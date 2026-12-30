"""Single source of truth for multi-currency detection and formatting (India INR / USA USD).

Keeps all existing India flows 100% unchanged (defaulting to INR / ₹).
"""

from __future__ import annotations

import re

# Known USA cities/airports/aliases (matches seeded service_locations + common variants).
_US_LOCATION_TOKENS = (
    "new york", "nyc", "manhattan", "brooklyn", "queens", "bronx", "staten island",
    "jfk", "laguardia", "lga", "newark", "ewr", "jersey city", "hoboken",
    "boston", "logan airport", "philadelphia", "philly", "washington", "dc",
    "albany", "buffalo", "niagara",
    "los angeles", "san francisco", "chicago", "miami", "seattle", "austin",
    "dallas", "houston", "atlanta", "denver", "orlando", "las vegas",
)

_US_STATES = {
    "new york", "new jersey", "massachusetts", "pennsylvania",
    "district of columbia", "california", "texas", "florida",
    "illinois", "washington", "georgia", "colorado", "nevada",
}

_US_WORD_RE = re.compile(
    r"\b(" + "|".join(re.escape(tok) for tok in sorted(_US_LOCATION_TOKENS, key=len, reverse=True)) + r")\b",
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


def is_us_location(city: str | None = None, state: str | None = None) -> bool:
    """True when the pickup/location string clearly refers to a USA city or state."""
    st = (state or "").strip().lower()
    if st in _US_STATES:
        return True
    text = (city or "").strip().lower()
    if not text:
        return False
    if text in ("usa", "us", "united states"):
        return True
    return bool(_US_WORD_RE.search(text))


def currency_for_city(city: str | None = None, state: str | None = None) -> dict[str, str]:
    """Return currency metadata dict for a city/state."""
    if is_us_location(city, state):
        return {"code": "USD", "symbol": "$", "label": "dollars"}
    return {"code": "INR", "symbol": "₹", "label": "rupees"}


def usd_fare(vehicle_kind: str, distance_km: float, *, is_airport: bool = False) -> dict[str, float]:
    """Calculate a realistic USD fare breakdown for a USA trip."""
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
