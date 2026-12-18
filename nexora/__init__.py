from pathlib import Path
from flask import Flask, jsonify, request

from config import Config
from nexora.db import close_db, init_db
from nexora.security import load_current_user, verify_csrf_token


def create_app(test_config: dict | None = None) -> Flask:
    root_dir = Path(__file__).resolve().parent.parent
    app = Flask(
        __name__,
        template_folder=str(root_dir / "templates"),
        static_folder=str(root_dir / "static"),
    )
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    init_db(app.config["DB_PATH"])
    app.teardown_appcontext(close_db)

    @app.before_request
    def _security_hooks():
        load_current_user()
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.path.startswith("/api/"):
            if not verify_csrf_token():
                return jsonify({"error": "Invalid or missing CSRF token."}), 403

    @app.after_request
    def _security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    from nexora.routes.pages import pages_bp
    from nexora.routes.auth_api import auth_api_bp
    from nexora.routes.transactions_api import transactions_api_bp
    from nexora.routes.budgets_api import budgets_api_bp
    from nexora.routes.goals_api import goals_api_bp
    from nexora.routes.currency_api import currency_api_bp
    from nexora.routes.intelligence_api import intelligence_api_bp
    from nexora.routes.ai_api import ai_api_bp
    from nexora.routes.reports_api import reports_api_bp
    from nexora.routes.settings_api import settings_api_bp
    from nexora.routes.agents_api import agents_api_bp
    from nexora.routes.upi_sync_api import upi_sync_api_bp

    app.register_blueprint(pages_bp)
    app.register_blueprint(auth_api_bp)
    app.register_blueprint(transactions_api_bp)
    app.register_blueprint(budgets_api_bp)
    app.register_blueprint(goals_api_bp)
    app.register_blueprint(currency_api_bp)
    app.register_blueprint(intelligence_api_bp)
    app.register_blueprint(ai_api_bp)
    app.register_blueprint(reports_api_bp)
    app.register_blueprint(settings_api_bp)
    app.register_blueprint(agents_api_bp)
    app.register_blueprint(upi_sync_api_bp)

    return app
