from datetime import datetime, timezone
from flask import Blueprint, current_app, g, jsonify, request

from nexora.db import get_db
from nexora.security import login_required, sanitize_text, validate_month_key
from nexora.services.analytics_service import fetch_converted_transactions, get_budget_overview

budgets_api_bp = Blueprint("budgets_api", __name__, url_prefix="/api/budgets")


@budgets_api_bp.route("", methods=["GET"])
@login_required
def list_budgets():
    month_key = (request.args.get("month") or datetime.now(timezone.utc).strftime("%Y-%m")).strip()
    if not validate_month_key(month_key):
        return jsonify({"error": "Invalid month format. Expected YYYY-MM."}), 400

    txs, currency, rates_info = fetch_converted_transactions(g.current_user["id"])
    overview = get_budget_overview(g.current_user["id"], month_key, currency, rates_info["rates"], txs)
    overview["reporting_currency"] = currency
    return jsonify(overview)


@budgets_api_bp.route("", methods=["POST"])
@login_required
def upsert_budget():
    data = request.get_json(silent=True) or {}
    category = sanitize_text(data.get("category", ""), 40)
    month_key = sanitize_text(data.get("month_key", ""), 10)
    currency = (data.get("currency") or g.current_user["preferred_currency"]).strip().upper()

    allowed = ["Overall"] + current_app.config["EXPENSE_CATEGORIES"]
    if category not in allowed:
        return jsonify({"error": f"Invalid budget category: {category}."}), 400
    if not validate_month_key(month_key):
        return jsonify({"error": "Invalid month_key. Expected YYYY-MM."}), 400
    if currency not in current_app.config["SUPPORTED_CURRENCIES"]:
        return jsonify({"error": "Unsupported currency."}), 400

    try:
        limit_amount = float(data.get("limit_amount"))
    except (TypeError, ValueError):
        return jsonify({"error": "Limit amount must be a valid number."}), 400
    if limit_amount <= 0:
        return jsonify({"error": "Budget limit must be greater than 0."}), 400

    db = get_db()
    db.execute(
        """
        INSERT INTO budgets (user_id, category, month_key, limit_amount, currency)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(user_id, category, month_key) DO UPDATE SET
            limit_amount = excluded.limit_amount,
            currency = excluded.currency,
            updated_at = datetime('now')
        """,
        (g.current_user["id"], category, month_key, round(limit_amount, 2), currency),
    )
    db.commit()
    return jsonify({"message": "Budget saved."}), 201


@budgets_api_bp.route("/<int:budget_id>", methods=["DELETE"])
@login_required
def delete_budget(budget_id: int):
    db = get_db()
    cur = db.execute(
        "DELETE FROM budgets WHERE id = ? AND user_id = ?",
        (budget_id, g.current_user["id"]),
    )
    db.commit()
    if cur.rowcount == 0:
        return jsonify({"error": "Budget not found."}), 404
    return jsonify({"message": "Budget deleted."})
