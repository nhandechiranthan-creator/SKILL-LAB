from flask import Blueprint, current_app, g, jsonify, request, session

from nexora.db import get_db
from nexora.security import hash_password, login_required, sanitize_text, validate_password_strength, verify_password
from nexora.services.ai_service import get_ai_status
from nexora.services.demo_service import clear_demo_portfolio, load_demo_portfolio

settings_api_bp = Blueprint("settings_api", __name__, url_prefix="/api/settings")


@settings_api_bp.route("", methods=["GET"])
@login_required
def get_settings():
    db = get_db()
    demo_count = db.execute(
        "SELECT COUNT(*) AS c FROM transactions WHERE user_id = ? AND is_demo = 1",
        (g.current_user["id"],),
    ).fetchone()["c"]
    return jsonify(
        {
            "user": g.current_user,
            "supported_currencies": current_app.config["SUPPORTED_CURRENCIES"],
            "ai_status": get_ai_status(),
            "demo_transactions_count": demo_count,
            "has_session_ai_key": bool(session.get("custom_gemini_key") or session.get("custom_openai_key")),
        }
    )


@settings_api_bp.route("/profile", methods=["PUT"])
@login_required
def update_profile():
    data = request.get_json(silent=True) or {}
    full_name = sanitize_text(data.get("full_name", ""), 80)
    if len(full_name) < 2:
        return jsonify({"error": "Full name must be at least 2 characters."}), 400
    db = get_db()
    db.execute("UPDATE users SET full_name = ? WHERE id = ?", (full_name, g.current_user["id"]))
    db.commit()
    return jsonify({"message": "Profile updated.", "full_name": full_name})


@settings_api_bp.route("/password", methods=["PUT"])
@login_required
def update_password():
    data = request.get_json(silent=True) or {}
    curr_pw = data.get("current_password") or ""
    new_pw = data.get("new_password") or ""

    db = get_db()
    row = db.execute("SELECT password_hash FROM users WHERE id = ?", (g.current_user["id"],)).fetchone()
    if not row or not verify_password(curr_pw, row["password_hash"]):
        return jsonify({"error": "Current password is incorrect."}), 401

    ok, msg = validate_password_strength(new_pw)
    if not ok:
        return jsonify({"error": msg}), 400

    db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new_pw), g.current_user["id"]))
    db.commit()
    return jsonify({"message": "Password updated successfully."})


@settings_api_bp.route("/ai-key", methods=["POST"])
@login_required
def set_session_ai_key():
    data = request.get_json(silent=True) or {}
    provider = (data.get("provider") or "gemini").strip().lower()
    api_key = (data.get("api_key") or "").strip()

    session.pop("custom_gemini_key", None)
    session.pop("custom_openai_key", None)

    if api_key:
        if provider == "openai":
            session["custom_openai_key"] = api_key
        else:
            session["custom_gemini_key"] = api_key

    return jsonify({"message": "Session AI configuration updated.", "ai_status": get_ai_status()})


@settings_api_bp.route("/demo/load", methods=["POST"])
@login_required
def load_demo():
    res = load_demo_portfolio(g.current_user["id"])
    return jsonify({"message": "Realistic Indian fintech demo portfolio loaded (tagged as demo data).", **res})


@settings_api_bp.route("/demo/clear", methods=["POST"])
@login_required
def clear_demo():
    removed = clear_demo_portfolio(g.current_user["id"])
    return jsonify({"message": f"Cleared {removed} demo transactions.", "removed": removed})
