from flask import Blueprint, current_app, g, redirect, render_template, request, session, url_for

from nexora.security import get_csrf_token, login_required

pages_bp = Blueprint("pages", __name__)


@pages_bp.route("/")
def landing_page():
    return render_template(
        "landing.html",
        is_authenticated=g.get("current_user") is not None,
    )


@pages_bp.route("/auth")
@pages_bp.route("/login")
@pages_bp.route("/register")
def auth_page():
    if g.get("current_user") is not None:
        return redirect(url_for("pages.app_shell"))
    mode = "register" if request.path == "/register" or request.args.get("mode") == "register" else "login"
    return render_template(
        "auth.html",
        mode=mode,
        csrf_token=get_csrf_token(),
    )


@pages_bp.route("/app")
@login_required
def app_shell():
    return render_template(
        "app.html",
        user=g.current_user,
        csrf_token=get_csrf_token(),
        currencies=current_app.config["SUPPORTED_CURRENCIES"],
        expense_categories=current_app.config["EXPENSE_CATEGORIES"],
        income_categories=current_app.config["INCOME_CATEGORIES"],
        payment_methods=current_app.config["PAYMENT_METHODS"],
    )


@pages_bp.route("/logout")
def logout_redirect():
    session.clear()
    return redirect(url_for("pages.landing_page"))
