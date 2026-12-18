from datetime import datetime, timedelta, timezone
import math
from flask import Blueprint, current_app, g, jsonify, request

from nexora.db import get_db
from nexora.security import login_required, sanitize_text
from nexora.services.currency_service import convert_amount, get_exchange_rates, get_user_currency

goals_api_bp = Blueprint("goals_api", __name__, url_prefix="/api/goals")
ALLOWED_GOAL_TYPES = {"Laptop", "College fees", "Travel", "Emergency fund", "Other"}


def _serialize_goal(row: dict, reporting_currency: str, usd_rates: dict) -> dict:
    target_conv = convert_amount(row["target_amount"], row["currency"], reporting_currency, usd_rates)
    curr_conv = convert_amount(row["current_amount"], row["currency"], reporting_currency, usd_rates)
    monthly_conv = convert_amount(row["monthly_contribution"], row["currency"], reporting_currency, usd_rates)

    remaining = max(0.0, round(target_conv - curr_conv, 2))
    pct = min(100.0, round((curr_conv / target_conv) * 100.0, 1)) if target_conv > 0 else 0.0
    completed = curr_conv >= target_conv

    est_months = None
    est_date = None
    if completed:
        est_months = 0
        est_date = datetime.now(timezone.utc).date().isoformat()
    elif monthly_conv > 0:
        est_months = int(math.ceil(remaining / monthly_conv))
        est_date = (datetime.now(timezone.utc).date() + timedelta(days=est_months * 30)).isoformat()

    return {
        "id": row["id"],
        "title": row["title"],
        "goal_type": row["goal_type"],
        "original_currency": row["currency"],
        "original_target": round(float(row["target_amount"]), 2),
        "original_current": round(float(row["current_amount"]), 2),
        "original_monthly_contribution": round(float(row["monthly_contribution"]), 2),
        "reporting_currency": reporting_currency,
        "target_amount": target_conv,
        "current_amount": curr_conv,
        "monthly_contribution": monthly_conv,
        "remaining_amount": remaining,
        "progress_percent": pct,
        "completed": completed,
        "estimated_months": est_months,
        "estimated_completion_date": est_date,
    }


@goals_api_bp.route("", methods=["GET"])
@login_required
def list_goals():
    user_id = g.current_user["id"]
    reporting_currency = get_user_currency(user_id)
    rates_info = get_exchange_rates()
    db = get_db()
    rows = db.execute(
        "SELECT id, title, goal_type, target_amount, current_amount, monthly_contribution, currency FROM goals WHERE user_id = ? ORDER BY id DESC",
        (user_id,),
    ).fetchall()
    goals = [_serialize_goal(dict(r), reporting_currency, rates_info["rates"]) for r in rows]
    return jsonify({"reporting_currency": reporting_currency, "goals": goals})


@goals_api_bp.route("", methods=["POST"])
@login_required
def create_goal():
    data = request.get_json(silent=True) or {}
    title = sanitize_text(data.get("title", ""), 80)
    goal_type = sanitize_text(data.get("goal_type", "Other"), 30)
    currency = (data.get("currency") or g.current_user["preferred_currency"]).strip().upper()

    if len(title) < 2:
        return jsonify({"error": "Goal title must be at least 2 characters."}), 400
    if goal_type not in ALLOWED_GOAL_TYPES:
        goal_type = "Other"
    if currency not in current_app.config["SUPPORTED_CURRENCIES"]:
        return jsonify({"error": "Unsupported currency."}), 400

    try:
        target = float(data.get("target_amount"))
        current_amt = float(data.get("current_amount", 0))
        monthly = float(data.get("monthly_contribution", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "Amounts must be valid numbers."}), 400

    if target <= 0 or current_amt < 0 or monthly < 0:
        return jsonify({"error": "Target must be > 0, and current/monthly amounts must be >= 0."}), 400

    db = get_db()
    cur = db.execute(
        """
        INSERT INTO goals (user_id, title, goal_type, target_amount, current_amount, monthly_contribution, currency)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (g.current_user["id"], title, goal_type, round(target, 2), round(current_amt, 2), round(monthly, 2), currency),
    )
    db.commit()
    return jsonify({"id": cur.lastrowid, "message": "Savings mission created."}), 201


@goals_api_bp.route("/<int:goal_id>", methods=["PUT"])
@login_required
def update_goal(goal_id: int):
    db = get_db()
    existing = db.execute(
        "SELECT id FROM goals WHERE id = ? AND user_id = ?",
        (goal_id, g.current_user["id"]),
    ).fetchone()
    if not existing:
        return jsonify({"error": "Goal not found."}), 404

    data = request.get_json(silent=True) or {}
    title = sanitize_text(data.get("title", ""), 80)
    goal_type = sanitize_text(data.get("goal_type", "Other"), 30)
    currency = (data.get("currency") or g.current_user["preferred_currency"]).strip().upper()

    if len(title) < 2:
        return jsonify({"error": "Goal title must be at least 2 characters."}), 400
    if goal_type not in ALLOWED_GOAL_TYPES:
        goal_type = "Other"
    if currency not in current_app.config["SUPPORTED_CURRENCIES"]:
        return jsonify({"error": "Unsupported currency."}), 400

    try:
        target = float(data.get("target_amount"))
        current_amt = float(data.get("current_amount", 0))
        monthly = float(data.get("monthly_contribution", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "Amounts must be valid numbers."}), 400

    if target <= 0 or current_amt < 0 or monthly < 0:
        return jsonify({"error": "Target must be > 0, and current/monthly amounts must be >= 0."}), 400

    db.execute(
        """
        UPDATE goals
        SET title = ?, goal_type = ?, target_amount = ?, current_amount = ?, monthly_contribution = ?,
            currency = ?, updated_at = datetime('now')
        WHERE id = ? AND user_id = ?
        """,
        (title, goal_type, round(target, 2), round(current_amt, 2), round(monthly, 2), currency, goal_id, g.current_user["id"]),
    )
    db.commit()
    return jsonify({"message": "Savings mission updated."})


@goals_api_bp.route("/<int:goal_id>/contribute", methods=["POST"])
@login_required
def contribute_goal(goal_id: int):
    data = request.get_json(silent=True) or {}
    try:
        amount = float(data.get("amount"))
    except (TypeError, ValueError):
        return jsonify({"error": "Contribution amount must be a valid number."}), 400
    if amount <= 0:
        return jsonify({"error": "Contribution must be greater than 0."}), 400

    db = get_db()
    row = db.execute(
        "SELECT id, current_amount, currency FROM goals WHERE id = ? AND user_id = ?",
        (goal_id, g.current_user["id"]),
    ).fetchone()
    if not row:
        return jsonify({"error": "Goal not found."}), 404

    source_curr = (data.get("currency") or row["currency"]).strip().upper()
    rates_info = get_exchange_rates()
    added_in_goal_curr = convert_amount(amount, source_curr, row["currency"], rates_info["rates"])

    db.execute(
        "UPDATE goals SET current_amount = ROUND(current_amount + ?, 2), updated_at = datetime('now') WHERE id = ? AND user_id = ?",
        (added_in_goal_curr, goal_id, g.current_user["id"]),
    )
    db.commit()
    return jsonify({"message": "Contribution added to mission."})


@goals_api_bp.route("/<int:goal_id>", methods=["DELETE"])
@login_required
def delete_goal(goal_id: int):
    db = get_db()
    cur = db.execute(
        "DELETE FROM goals WHERE id = ? AND user_id = ?",
        (goal_id, g.current_user["id"]),
    )
    db.commit()
    if cur.rowcount == 0:
        return jsonify({"error": "Goal not found."}), 404
    return jsonify({"message": "Savings mission deleted."})
