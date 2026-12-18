from datetime import datetime, timezone
import json
from flask import Blueprint, current_app, g, jsonify, request

from nexora.agents.agent_audit import get_recent_runs, get_run_detail, list_proposals, log_agent_step, update_run_stage
from nexora.agents.agent_memory import get_all_memory
from nexora.agents.agent_orchestrator import run_autopilot
from nexora.agents.agent_tools import AGENT_TOOL_ALLOWLISTS, resolve_proposal
from nexora.agents.receipt_agent import process_receipt_upload
from nexora.db import get_db
from nexora.security import login_required, sanitize_text, validate_iso_date

agents_api_bp = Blueprint("agents_api", __name__, url_prefix="/api/agents")

AGENT_CATALOG = [
    {
        "code": "Agent A",
        "name": "Expense Intelligence Agent",
        "focus": "Categorization, duplicate detection & unusual spend flagging",
        "tools": sorted(AGENT_TOOL_ALLOWLISTS["Expense Intelligence Agent"]),
    },
    {
        "code": "Agent B",
        "name": "Budget Guardian Agent",
        "focus": "Monthly/category budget monitoring, weekly summaries & cap proposals",
        "tools": sorted(AGENT_TOOL_ALLOWLISTS["Budget Guardian Agent"]),
    },
    {
        "code": "Agent C",
        "name": "Financial Goal Strategist",
        "focus": "Goal feasibility math, category cuts & savings plan drafting",
        "tools": sorted(AGENT_TOOL_ALLOWLISTS["Financial Goal Strategist"]),
    },
    {
        "code": "Agent D",
        "name": "Subscription Detective",
        "focus": "Recurring charges, repeated small purchases & cost creep evidence",
        "tools": sorted(AGENT_TOOL_ALLOWLISTS["Subscription Detective"]),
    },
    {
        "code": "Agent E",
        "name": "Financial Simulation Agent",
        "focus": "Future Wallet, Time Machine & alternative budget simulations",
        "tools": sorted(AGENT_TOOL_ALLOWLISTS["Financial Simulation Agent"]),
    },
    {
        "code": "Agent F",
        "name": "Receipt Intelligence Agent",
        "focus": "Receipt image OCR extraction, field parsing & verification staging",
        "tools": sorted(AGENT_TOOL_ALLOWLISTS["Receipt Intelligence Agent"]),
    },
]


@agents_api_bp.route("/centre", methods=["GET"])
@login_required
def agent_centre():
    user_id = g.current_user["id"]
    return jsonify(
        {
            "catalog": AGENT_CATALOG,
            "runs": get_recent_runs(user_id, limit=12),
            "pending_proposals": list_proposals(user_id, status="pending"),
            "all_proposals": list_proposals(user_id),
            "memory": get_all_memory(user_id),
        }
    )


@agents_api_bp.route("/autopilot", methods=["POST"])
@login_required
def autopilot():
    data = request.get_json(silent=True) or {}
    user_request = sanitize_text(data.get("request", ""), 400)
    if len(user_request) < 3:
        return jsonify({"error": "Please enter a financial goal or request for Financial Autopilot."}), 400

    result = run_autopilot(g.current_user["id"], user_request, trigger_type="autopilot")
    return jsonify(result)


@agents_api_bp.route("/runs/<int:run_id>", methods=["GET"])
@login_required
def run_detail(run_id: int):
    detail = get_run_detail(g.current_user["id"], run_id)
    if not detail:
        return jsonify({"error": "Agent run not found."}), 404
    return jsonify({"run": detail})


@agents_api_bp.route("/proposals/<int:proposal_id>/resolve", methods=["POST"])
@login_required
def resolve(proposal_id: int):
    data = request.get_json(silent=True) or {}
    decision = (data.get("decision") or "").strip().lower()
    user_id = g.current_user["id"]

    try:
        outcome = resolve_proposal(user_id, proposal_id, decision)
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"Failed to execute proposal: {exc}"}), 500

    # If all proposals for the parent run are now resolved, mark run timeline Completed
    db = get_db()
    prop_row = db.execute("SELECT run_id FROM agent_proposals WHERE id = ? AND user_id = ?", (proposal_id, user_id)).fetchone()
    if prop_row and prop_row["run_id"]:
        run_id = prop_row["run_id"]
        remaining = db.execute(
            "SELECT COUNT(*) AS c FROM agent_proposals WHERE run_id = ? AND user_id = ? AND status = 'pending'",
            (run_id, user_id),
        ).fetchone()["c"]
        if remaining == 0:
            run_row = db.execute("SELECT timeline_json FROM agent_runs WHERE id = ? AND user_id = ?", (run_id, user_id)).fetchone()
            if run_row:
                timeline = json.loads(run_row["timeline_json"] or "[]")
                now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                for item in timeline:
                    if item.get("stage") == "User approval":
                        item["status"] = "completed"
                        item["detail"] = "All proposed actions reviewed by user."
                        item["timestamp"] = now_iso
                    elif item.get("stage") == "Completed":
                        item["status"] = "completed"
                        item["detail"] = "Autopilot workflow completed."
                        item["timestamp"] = now_iso
                update_run_stage(run_id, user_id, "Completed", timeline, status="completed")

    return jsonify(outcome)


@agents_api_bp.route("/receipt/scan", methods=["POST"])
@login_required
def scan_receipt():
    file_obj = request.files.get("file")
    override_text = sanitize_text(request.form.get("ocr_text", ""), 3000)

    if not file_obj and not override_text:
        return jsonify({"error": "Please upload a receipt image file."}), 400

    filename = file_obj.filename if file_obj else "manual_receipt.txt"
    image_bytes = file_obj.read() if file_obj else b""
    if file_obj and len(image_bytes) == 0 and not override_text:
        return jsonify({"error": "Uploaded file is empty."}), 400

    try:
        result = process_receipt_upload(g.current_user["id"], image_bytes, filename, override_text=override_text)
        return jsonify(result)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@agents_api_bp.route("/receipt/confirm", methods=["POST"])
@login_required
def confirm_receipt():
    data = request.get_json(silent=True) or {}
    user_id = g.current_user["id"]

    try:
        amount = float(data.get("amount"))
    except (TypeError, ValueError):
        return jsonify({"error": "Receipt amount must be a valid positive number."}), 400
    if amount <= 0:
        return jsonify({"error": "Receipt amount must be greater than 0."}), 400

    currency = (data.get("currency") or g.current_user["preferred_currency"]).strip().upper()
    if currency not in current_app.config["SUPPORTED_CURRENCIES"]:
        return jsonify({"error": "Unsupported currency."}), 400

    category = sanitize_text(data.get("category", "Other"), 40)
    if category not in current_app.config["EXPENSE_CATEGORIES"]:
        return jsonify({"error": f"Invalid expense category: {category}."}), 400

    payment_method = sanitize_text(data.get("payment_method", "UPI"), 40)
    if payment_method not in current_app.config["PAYMENT_METHODS"]:
        return jsonify({"error": f"Invalid payment method: {payment_method}."}), 400

    tx_date = sanitize_text(data.get("tx_date", ""), 20)
    if not validate_iso_date(tx_date):
        return jsonify({"error": "Date must be in YYYY-MM-DD format."}), 400

    notes = sanitize_text(data.get("notes", "Scanned Receipt"), 240)
    run_id = data.get("run_id")

    db = get_db()
    cur = db.execute(
        """
        INSERT INTO transactions (user_id, tx_type, amount, currency, category, payment_method, tx_date, notes)
        VALUES (?, 'expense', ?, ?, ?, ?, ?, ?)
        """,
        (user_id, round(amount, 2), currency, category, payment_method, tx_date, notes),
    )
    tx_id = cur.lastrowid
    db.commit()

    if run_id:
        try:
            r_id = int(run_id)
            log_agent_step(
                r_id, user_id, 3, "Receipt Intelligence Agent",
                "Save user-verified receipt expense into ledger",
                "user_confirm_receipt", {"amount": round(amount, 2), "currency": currency, "category": category},
                {"transaction_id": tx_id},
                "completed", 1,
            )
            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            timeline = [
                {"stage": "Request received", "status": "completed", "detail": "Receipt uploaded", "timestamp": now_iso},
                {"stage": "Agent execution", "status": "completed", "detail": f"Extracted & categorized as {category}", "timestamp": now_iso},
                {"stage": "User approval", "status": "completed", "detail": "Verified & confirmed by user.", "timestamp": now_iso},
                {"stage": "Completed", "status": "completed", "detail": f"Saved as transaction #{tx_id}.", "timestamp": now_iso},
            ]
            update_run_stage(
                r_id, user_id, "Completed", timeline,
                status="completed",
                summary=f"Confirmed and saved receipt '{notes}' ({round(amount, 2)} {currency}) as #{tx_id}.",
            )
        except Exception:
            pass

    return jsonify({"id": tx_id, "message": "Verified receipt saved to transactions."}), 201
