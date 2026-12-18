from flask import Blueprint, current_app, g, jsonify, request

from nexora.db import get_db
from nexora.security import login_required, sanitize_text, validate_iso_date
from nexora.services.analytics_service import fetch_converted_transactions

transactions_api_bp = Blueprint("transactions_api", __name__, url_prefix="/api/transactions")


def _validate_tx_payload(data: dict) -> tuple[dict | None, str | None]:
    tx_type = (data.get("tx_type") or "").strip().lower()
    if tx_type not in ("expense", "income"):
        return None, "Transaction type must be 'expense' or 'income'."

    try:
        amount = float(data.get("amount"))
    except (TypeError, ValueError):
        return None, "Amount must be a valid positive number."
    if amount <= 0 or amount > 1_000_000_000:
        return None, "Amount must be greater than 0."

    currency = (data.get("currency") or current_app.config["DEFAULT_CURRENCY"]).strip().upper()
    if currency not in current_app.config["SUPPORTED_CURRENCIES"]:
        return None, f"Unsupported currency: {currency}."

    allowed_cats = (
        current_app.config["EXPENSE_CATEGORIES"]
        if tx_type == "expense"
        else current_app.config["INCOME_CATEGORIES"]
    )
    category = sanitize_text(data.get("category", ""), 40)
    if category not in allowed_cats:
        return None, f"Invalid {tx_type} category: {category}."

    payment_method = sanitize_text(data.get("payment_method", ""), 40)
    if payment_method not in current_app.config["PAYMENT_METHODS"]:
        return None, f"Invalid payment method: {payment_method}."

    tx_date = sanitize_text(data.get("tx_date", ""), 20)
    if not validate_iso_date(tx_date):
        return None, "Date must be in YYYY-MM-DD format."

    notes = sanitize_text(data.get("notes", ""), 240)
    return {
        "tx_type": tx_type,
        "amount": round(amount, 2),
        "currency": currency,
        "category": category,
        "payment_method": payment_method,
        "tx_date": tx_date,
        "notes": notes,
    }, None


@transactions_api_bp.route("", methods=["GET"])
@login_required
def list_transactions():
    user_id = g.current_user["id"]
    txs, reporting_currency, rates_info = fetch_converted_transactions(user_id)

    tx_type = (request.args.get("type") or "all").strip().lower()
    category = (request.args.get("category") or "").strip()
    payment_method = (request.args.get("payment_method") or "").strip()
    search = (request.args.get("search") or "").strip().lower()
    date_from = (request.args.get("date_from") or "").strip()
    date_to = (request.args.get("date_to") or "").strip()
    month = (request.args.get("month") or "").strip()

    filtered = []
    for t in txs:
        if tx_type in ("expense", "income") and t["tx_type"] != tx_type:
            continue
        if category and category != "All" and t["category"] != category:
            continue
        if payment_method and payment_method != "All" and t["payment_method"] != payment_method:
            continue
        if month and not t["tx_date"].startswith(month):
            continue
        if date_from and t["tx_date"] < date_from:
            continue
        if date_to and t["tx_date"] > date_to:
            continue
        if search:
            haystack = f"{t['category']} {t['payment_method']} {t['notes']} {t['original_currency']} {t['original_amount']}".lower()
            if search not in haystack:
                continue
        filtered.append(t)

    return jsonify(
        {
            "reporting_currency": reporting_currency,
            "rate_status_label": rates_info["status_label"],
            "count": len(filtered),
            "transactions": filtered,
        }
    )


@transactions_api_bp.route("", methods=["POST"])
@login_required
def create_transaction():
    data = request.get_json(silent=True) or {}
    cleaned, err = _validate_tx_payload(data)
    if err:
        return jsonify({"error": err}), 400

    db = get_db()
    cur = db.execute(
        """
        INSERT INTO transactions (user_id, tx_type, amount, currency, category, payment_method, tx_date, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            g.current_user["id"],
            cleaned["tx_type"],
            cleaned["amount"],
            cleaned["currency"],
            cleaned["category"],
            cleaned["payment_method"],
            cleaned["tx_date"],
            cleaned["notes"],
        ),
    )
    db.commit()
    return jsonify({"id": cur.lastrowid, "message": "Transaction recorded."}), 201


@transactions_api_bp.route("/<int:tx_id>", methods=["PUT"])
@login_required
def update_transaction(tx_id: int):
    db = get_db()
    owner = db.execute(
        "SELECT id FROM transactions WHERE id = ? AND user_id = ?",
        (tx_id, g.current_user["id"]),
    ).fetchone()
    if not owner:
        return jsonify({"error": "Transaction not found."}), 404

    data = request.get_json(silent=True) or {}
    cleaned, err = _validate_tx_payload(data)
    if err:
        return jsonify({"error": err}), 400

    db.execute(
        """
        UPDATE transactions
        SET tx_type = ?, amount = ?, currency = ?, category = ?, payment_method = ?,
            tx_date = ?, notes = ?, updated_at = datetime('now')
        WHERE id = ? AND user_id = ?
        """,
        (
            cleaned["tx_type"],
            cleaned["amount"],
            cleaned["currency"],
            cleaned["category"],
            cleaned["payment_method"],
            cleaned["tx_date"],
            cleaned["notes"],
            tx_id,
            g.current_user["id"],
        ),
    )
    db.commit()
    return jsonify({"message": "Transaction updated."})


@transactions_api_bp.route("/<int:tx_id>", methods=["DELETE"])
@login_required
def delete_transaction(tx_id: int):
    db = get_db()
    cur = db.execute(
        "DELETE FROM transactions WHERE id = ? AND user_id = ?",
        (tx_id, g.current_user["id"]),
    )
    db.commit()
    if cur.rowcount == 0:
        return jsonify({"error": "Transaction not found."}), 404
    return jsonify({"message": "Transaction deleted."})
