import json
from flask import Blueprint, g, jsonify, request

from nexora.db import get_db
from nexora.security import login_required, sanitize_text
from nexora.services.analytics_service import build_dashboard_summary
from nexora.services.intelligence_service import (
    analyze_spending_dna,
    detect_invisible_money,
    run_financial_time_machine,
    run_stress_test,
    simulate_future_wallet,
)

intelligence_api_bp = Blueprint("intelligence_api", __name__, url_prefix="/api")


@intelligence_api_bp.route("/dashboard", methods=["GET"])
@login_required
def dashboard():
    month_key = request.args.get("month")
    data = build_dashboard_summary(g.current_user["id"], month_key=month_key)
    return jsonify(data)


@intelligence_api_bp.route("/future-wallet", methods=["POST"])
@login_required
def future_wallet():
    params = request.get_json(silent=True) or {}
    try:
        result = simulate_future_wallet(g.current_user["id"], params)
        return jsonify(result)
    except (TypeError, ValueError) as exc:
        return jsonify({"error": f"Invalid simulation parameters: {exc}"}), 400


@intelligence_api_bp.route("/invisible-money", methods=["GET"])
@login_required
def invisible_money():
    return jsonify(detect_invisible_money(g.current_user["id"]))


@intelligence_api_bp.route("/spending-dna", methods=["GET"])
@login_required
def spending_dna():
    return jsonify(analyze_spending_dna(g.current_user["id"]))


@intelligence_api_bp.route("/time-machine", methods=["POST"])
@login_required
def time_machine():
    params = request.get_json(silent=True) or {}
    try:
        return jsonify(run_financial_time_machine(g.current_user["id"], params))
    except (TypeError, ValueError) as exc:
        return jsonify({"error": f"Invalid Time Machine parameters: {exc}"}), 400


@intelligence_api_bp.route("/stress-test", methods=["POST"])
@login_required
def stress_test():
    params = request.get_json(silent=True) or {}
    try:
        return jsonify(run_stress_test(g.current_user["id"], params))
    except (TypeError, ValueError) as exc:
        return jsonify({"error": f"Invalid Stress Test parameters: {exc}"}), 400


@intelligence_api_bp.route("/scenarios", methods=["GET"])
@login_required
def list_scenarios():
    s_type = (request.args.get("type") or "").strip()
    db = get_db()
    if s_type:
        rows = db.execute(
            "SELECT id, scenario_type, name, params_json, created_at FROM financial_scenarios WHERE user_id = ? AND scenario_type = ? ORDER BY id DESC",
            (g.current_user["id"], s_type),
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT id, scenario_type, name, params_json, created_at FROM financial_scenarios WHERE user_id = ? ORDER BY id DESC",
            (g.current_user["id"],),
        ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["params"] = json.loads(d.pop("params_json"))
        items.append(d)
    return jsonify({"scenarios": items})


@intelligence_api_bp.route("/scenarios", methods=["POST"])
@login_required
def save_scenario():
    data = request.get_json(silent=True) or {}
    s_type = sanitize_text(data.get("scenario_type", "future_wallet"), 40)
    name = sanitize_text(data.get("name", ""), 80)
    params = data.get("params") or {}
    if len(name) < 2:
        return jsonify({"error": "Scenario name must be at least 2 characters."}), 400
    if not isinstance(params, dict):
        return jsonify({"error": "Invalid scenario parameters."}), 400

    db = get_db()
    cur = db.execute(
        "INSERT INTO financial_scenarios (user_id, scenario_type, name, params_json) VALUES (?, ?, ?, ?)",
        (g.current_user["id"], s_type, name, json.dumps(params)),
    )
    db.commit()
    return jsonify({"id": cur.lastrowid, "message": "Scenario saved."}), 201


@intelligence_api_bp.route("/scenarios/<int:scenario_id>", methods=["DELETE"])
@login_required
def delete_scenario(scenario_id: int):
    db = get_db()
    cur = db.execute(
        "DELETE FROM financial_scenarios WHERE id = ? AND user_id = ?",
        (scenario_id, g.current_user["id"]),
    )
    db.commit()
    if cur.rowcount == 0:
        return jsonify({"error": "Scenario not found."}), 404
    return jsonify({"message": "Scenario deleted."})
