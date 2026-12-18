from flask import Blueprint, current_app, g, jsonify, request

from nexora.db import get_db
from nexora.security import login_required
from nexora.services.currency_service import convert_amount, get_exchange_rates, get_user_currency

currency_api_bp = Blueprint("currency_api", __name__, url_prefix="/api/currency")


@currency_api_bp.route("/rates", methods=["GET"])
@login_required
def rates():
    force_refresh = request.args.get("refresh") == "1"
    bundle = get_exchange_rates(force_refresh=force_refresh)
    pref = get_user_currency(g.current_user["id"])
    return jsonify(
        {
            "preferred_currency": pref,
            "supported_currencies": current_app.config["SUPPORTED_CURRENCIES"],
            "base": bundle["base"],
            "rates": bundle["rates"],
            "is_live": bundle["is_live"],
            "rate_status": bundle["rate_status"],
            "status_label": bundle["status_label"],
            "fetched_at": bundle["fetched_at"],
            "next_update_at": bundle["next_update_at"],
        }
    )


@currency_api_bp.route("/convert", methods=["POST"])
@login_required
def convert():
    data = request.get_json(silent=True) or {}
    try:
        amount = float(data.get("amount", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "Amount must be a valid number."}), 400
    if amount < 0:
        return jsonify({"error": "Amount cannot be negative."}), 400

    from_curr = (data.get("from_currency") or "INR").strip().upper()
    to_curr = (data.get("to_currency") or "USD").strip().upper()
    supported = current_app.config["SUPPORTED_CURRENCIES"]
    if from_curr not in supported or to_curr not in supported:
        return jsonify({"error": "Unsupported currency code."}), 400

    bundle = get_exchange_rates(force_refresh=bool(data.get("refresh")))
    converted = convert_amount(amount, from_curr, to_curr, bundle["rates"])
    unit_rate = convert_amount(1.0, from_curr, to_curr, bundle["rates"])

    return jsonify(
        {
            "amount": round(amount, 2),
            "from_currency": from_curr,
            "to_currency": to_curr,
            "converted_amount": converted,
            "unit_rate": unit_rate,
            "is_live": bundle["is_live"],
            "rate_status": bundle["rate_status"],
            "status_label": bundle["status_label"],
            "fetched_at": bundle["fetched_at"],
        }
    )


@currency_api_bp.route("/preference", methods=["PUT"])
@login_required
def update_preference():
    data = request.get_json(silent=True) or {}
    currency = (data.get("currency") or "").strip().upper()
    if currency not in current_app.config["SUPPORTED_CURRENCIES"]:
        return jsonify({"error": f"Unsupported currency: {currency}."}), 400

    db = get_db()
    db.execute(
        """
        INSERT INTO currency_preferences (user_id, preferred_currency, updated_at)
        VALUES (?, ?, datetime('now'))
        ON CONFLICT(user_id) DO UPDATE SET
            preferred_currency = excluded.preferred_currency,
            updated_at = datetime('now')
        """,
        (g.current_user["id"], currency),
    )
    db.commit()
    return jsonify({"preferred_currency": currency, "message": f"Reporting currency set to {currency}."})
