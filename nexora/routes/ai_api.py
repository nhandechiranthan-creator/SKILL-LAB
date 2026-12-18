from flask import Blueprint, g, jsonify, request

from nexora.db import get_db
from nexora.security import login_required, sanitize_text
from nexora.services.ai_service import ask_nexora_assistant, get_ai_status, get_chat_history

ai_api_bp = Blueprint("ai_api", __name__, url_prefix="/api/ai")


@ai_api_bp.route("/status", methods=["GET"])
@login_required
def status():
    return jsonify(get_ai_status())


@ai_api_bp.route("/history", methods=["GET"])
@login_required
def history():
    return jsonify(
        {
            "status": get_ai_status(),
            "messages": get_chat_history(g.current_user["id"]),
        }
    )


@ai_api_bp.route("/ask", methods=["POST"])
@login_required
def ask():
    data = request.get_json(silent=True) or {}
    question = sanitize_text(data.get("question", ""), 500)
    if len(question) < 2:
        return jsonify({"error": "Please enter a question for NEXORA AI."}), 400
    result = ask_nexora_assistant(g.current_user["id"], question)
    return jsonify(result)


@ai_api_bp.route("/history", methods=["DELETE"])
@login_required
def clear_history():
    db = get_db()
    db.execute("DELETE FROM ai_chat_history WHERE user_id = ?", (g.current_user["id"],))
    db.commit()
    return jsonify({"message": "Conversation history cleared."})
