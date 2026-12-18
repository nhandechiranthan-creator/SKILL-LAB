import json
from datetime import datetime, timezone
import requests
from flask import current_app

from nexora.db import get_db

# Static baseline rates relative to 1 USD (used ONLY when live API and DB cache are unavailable).
STATIC_USD_FALLBACK_RATES = {
    "USD": 1.0,
    "INR": 84.50,
    "EUR": 0.92,
    "GBP": 0.79,
    "JPY": 153.20,
    "AED": 3.6725,
    "AUD": 1.54,
    "CAD": 1.40,
    "SGD": 1.34,
    "CHF": 0.88,
    "CNY": 7.24,
    "SAR": 3.75,
    "KRW": 1395.0,
    "NZD": 1.69,
    "ZAR": 18.10,
    "HKD": 7.78,
    "THB": 34.40,
    "MYR": 4.46,
    "BRL": 5.80,
    "SEK": 10.95,
}
STATIC_FALLBACK_TIMESTAMP = "2026-12-17T00:00:00Z"
CACHE_TTL_SECONDS = 3600


def _parse_iso(ts: str) -> datetime | None:
    if not ts:
        return None
    try:
        normalized = ts.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def get_exchange_rates(force_refresh: bool = False) -> dict:
    """
    Return USD-based exchange rates with explicit live vs cached provenance.
    Never labels cached or static fallback rates as live.
    """
    db = get_db()
    cached_row = db.execute(
        "SELECT base_currency, rates_json, source, fetched_at, next_update_at FROM exchange_rates_cache WHERE base_currency = 'USD'"
    ).fetchone()

    now_utc = datetime.now(timezone.utc)
    if cached_row and not force_refresh:
        fetched_dt = _parse_iso(cached_row["fetched_at"])
        if fetched_dt and (now_utc - fetched_dt).total_seconds() < CACHE_TTL_SECONDS:
            rates = json.loads(cached_row["rates_json"])
            is_live_origin = cached_row["source"] == "live_api"
            return {
                "base": "USD",
                "rates": rates,
                "is_live": False,
                "rate_status": "cached_from_live_api" if is_live_origin else "static_fallback",
                "status_label": (
                    f"Cached API Rate (fetched {cached_row['fetched_at']})"
                    if is_live_origin
                    else "Cached Static Fallback Rate (offline)"
                ),
                "fetched_at": cached_row["fetched_at"],
                "next_update_at": cached_row["next_update_at"],
            }

    # Attempt live fetch from open.er-api.com (no API key required, supports all 20 currencies).
    try:
        resp = requests.get("https://open.er-api.com/v6/latest/USD", timeout=4.5)
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("result") == "success" and isinstance(payload.get("rates"), dict):
            supported = current_app.config["SUPPORTED_CURRENCIES"].keys()
            filtered_rates = {
                code: float(payload["rates"].get(code, STATIC_USD_FALLBACK_RATES.get(code, 1.0)))
                for code in supported
            }
            filtered_rates["USD"] = 1.0
            fetched_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
            next_iso = payload.get("time_next_update_utc") or ""

            db.execute(
                """
                INSERT INTO exchange_rates_cache (base_currency, rates_json, source, fetched_at, next_update_at)
                VALUES ('USD', ?, 'live_api', ?, ?)
                ON CONFLICT(base_currency) DO UPDATE SET
                    rates_json = excluded.rates_json,
                    source = excluded.source,
                    fetched_at = excluded.fetched_at,
                    next_update_at = excluded.next_update_at
                """,
                (json.dumps(filtered_rates), fetched_iso, next_iso),
            )
            db.commit()
            return {
                "base": "USD",
                "rates": filtered_rates,
                "is_live": True,
                "rate_status": "live_api",
                "status_label": f"Live Exchange Rate (updated {fetched_iso})",
                "fetched_at": fetched_iso,
                "next_update_at": next_iso,
            }
    except Exception:
        pass

    # Fallback 1: previously stored DB cache (explicitly marked cached, not live).
    if cached_row:
        rates = json.loads(cached_row["rates_json"])
        return {
            "base": "USD",
            "rates": rates,
            "is_live": False,
            "rate_status": "cached_db_fallback",
            "status_label": f"Cached Fallback Rate (last fetched {cached_row['fetched_at']} — live API unreachable)",
            "fetched_at": cached_row["fetched_at"],
            "next_update_at": cached_row["next_update_at"],
        }

    # Fallback 2: built-in static baseline (explicitly marked static fallback, not live).
    return {
        "base": "USD",
        "rates": dict(STATIC_USD_FALLBACK_RATES),
        "is_live": False,
        "rate_status": "static_fallback",
        "status_label": f"Static Fallback Rate (offline reference {STATIC_FALLBACK_TIMESTAMP} — not live)",
        "fetched_at": STATIC_FALLBACK_TIMESTAMP,
        "next_update_at": None,
    }


def convert_amount(amount: float, from_currency: str, to_currency: str, usd_rates: dict[str, float]) -> float:
    from_code = (from_currency or "INR").upper()
    to_code = (to_currency or "INR").upper()
    if from_code == to_code:
        return round(float(amount), 2)
    from_rate = float(usd_rates.get(from_code) or STATIC_USD_FALLBACK_RATES.get(from_code, 1.0))
    to_rate = float(usd_rates.get(to_code) or STATIC_USD_FALLBACK_RATES.get(to_code, 1.0))
    if from_rate <= 0:
        from_rate = 1.0
    usd_value = float(amount) / from_rate
    return round(usd_value * to_rate, 2)


def get_user_currency(user_id: int) -> str:
    db = get_db()
    row = db.execute(
        "SELECT preferred_currency FROM currency_preferences WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if row and row["preferred_currency"] in current_app.config["SUPPORTED_CURRENCIES"]:
        return row["preferred_currency"]
    return current_app.config["DEFAULT_CURRENCY"]
