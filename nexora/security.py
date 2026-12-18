import re
import secrets
from datetime import datetime
from functools import wraps
from flask import current_app, g, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from nexora.db import get_db

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def hash_password(password: str) -> str:
    return generate_password_hash(password, method="pbkdf2:sha256", salt_length=16)


def verify_password(password: str, password_hash: str) -> bool:
    return check_password_hash(password_hash, password)


def validate_email(email: str) -> bool:
    return bool(email and len(email) <= 254 and EMAIL_RE.match(email.strip()))


def validate_password_strength(password: str) -> tuple[bool, str]:
    if not password or len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return False, "Password must include at least one letter and one number."
    return True, ""


def validate_iso_date(value: str) -> bool:
    try:
        datetime.strptime(value.strip(), "%Y-%m-%d")
        return True
    except (ValueError, AttributeError):
        return False


def validate_month_key(value: str) -> bool:
    try:
        datetime.strptime(value.strip(), "%Y-%m")
        return True
    except (ValueError, AttributeError):
        return False


def sanitize_text(value: str, max_len: int = 300) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = " ".join(value.strip().split())
    return cleaned[:max_len]


def get_csrf_token() -> str:
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def verify_csrf_token() -> bool:
    expected = session.get("_csrf_token")
    if not expected:
        return False
    provided = request.headers.get("X-CSRF-Token")
    if not provided and request.is_json:
        payload = request.get_json(silent=True) or {}
        provided = payload.get("_csrf_token")
    if not provided:
        provided = request.form.get("_csrf_token")
    return bool(provided and secrets.compare_digest(str(provided), str(expected)))


def load_current_user() -> None:
    user_id = session.get("user_id")
    g.current_user = None
    if not user_id:
        return
    db = get_db()
    row = db.execute(
        """
        SELECT u.id, u.full_name, u.email, u.created_at,
               COALESCE(cp.preferred_currency, ?) AS preferred_currency
        FROM users u
        LEFT JOIN currency_preferences cp ON cp.user_id = u.id
        WHERE u.id = ?
        """,
        (current_app.config["DEFAULT_CURRENCY"], user_id),
    ).fetchone()
    if row:
        g.current_user = dict(row)
    else:
        session.clear()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if g.get("current_user") is None:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Authentication required."}), 401
            return redirect(url_for("pages.auth_page"))
        return fn(*args, **kwargs)

    return wrapper
