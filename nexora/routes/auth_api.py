from flask import Blueprint, current_app, g, jsonify, request, session

from nexora.db import get_db
from nexora.security import (
    get_csrf_token,
    hash_password,
    login_required,
    sanitize_text,
    validate_email,
    validate_password_strength,
    verify_password,
)

auth_api_bp = Blueprint("auth_api", __name__, url_prefix="/api/auth")


@auth_api_bp.route("/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    full_name = sanitize_text(data.get("full_name", ""), 80)
    email = sanitize_text(data.get("email", ""), 254).lower()
    password = data.get("password") or ""
    confirm_password = data.get("confirm_password") or ""

    if len(full_name) < 2:
        return jsonify({"error": "Full name must be at least 2 characters."}), 400
    if not validate_email(email):
        return jsonify({"error": "Please enter a valid email address."}), 400
    ok_pw, pw_msg = validate_password_strength(password)
    if not ok_pw:
        return jsonify({"error": pw_msg}), 400
    if password != confirm_password:
        return jsonify({"error": "Passwords do not match."}), 400

    db = get_db()
    existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if existing:
        return jsonify({"error": "An account with this email already exists."}), 409

    pw_hash = hash_password(password)
    cur = db.execute(
        "INSERT INTO users (full_name, email, password_hash) VALUES (?, ?, ?)",
        (full_name, email, pw_hash),
    )
    user_id = cur.lastrowid
    db.execute(
        "INSERT INTO currency_preferences (user_id, preferred_currency) VALUES (?, ?)",
        (user_id, current_app.config["DEFAULT_CURRENCY"]),
    )
    db.commit()

    session.clear()
    session.permanent = True
    session["user_id"] = user_id
    new_csrf = get_csrf_token()

    return jsonify(
        {
            "message": "Account created successfully.",
            "csrf_token": new_csrf,
            "user": {
                "id": user_id,
                "full_name": full_name,
                "email": email,
                "preferred_currency": current_app.config["DEFAULT_CURRENCY"],
            },
        }
    ), 201


@auth_api_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = sanitize_text(data.get("email", ""), 254).lower()
    password = data.get("password") or ""

    if not validate_email(email) or not password:
        return jsonify({"error": "Email and password are required."}), 400

    db = get_db()
    user = db.execute(
        """
        SELECT u.id, u.full_name, u.email, u.password_hash,
               COALESCE(cp.preferred_currency, ?) AS preferred_currency
        FROM users u
        LEFT JOIN currency_preferences cp ON cp.user_id = u.id
        WHERE u.email = ?
        """,
        (current_app.config["DEFAULT_CURRENCY"], email),
    ).fetchone()

    if not user or not verify_password(password, user["password_hash"]):
        return jsonify({"error": "Invalid email or password."}), 401

    session.clear()
    session.permanent = True
    session["user_id"] = user["id"]
    new_csrf = get_csrf_token()

    return jsonify(
        {
            "message": "Signed in successfully.",
            "csrf_token": new_csrf,
            "user": {
                "id": user["id"],
                "full_name": user["full_name"],
                "email": user["email"],
                "preferred_currency": user["preferred_currency"],
            },
        }
    )


@auth_api_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    return jsonify({"message": "Signed out."})


@auth_api_bp.route("/me", methods=["GET"])
@login_required
def me():
    return jsonify({"user": g.current_user})
