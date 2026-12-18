from flask import Blueprint, Response, g, jsonify, request

from nexora.security import login_required, sanitize_text
from nexora.services.upi_sync_service import (
    ALLOWED_SOURCE_APPS,
    cancel_import_batch,
    confirm_import_batch,
    create_import_preview,
    get_batch_detail,
    list_import_batches,
)

upi_sync_api_bp = Blueprint("upi_sync_api", __name__, url_prefix="/api/upi-sync")


@upi_sync_api_bp.route("/overview", methods=["GET"])
@login_required
def overview():
    user_id = g.current_user["id"]
    batches = list_import_batches(user_id, limit=15)
    latest_batch = get_batch_detail(user_id, batches[0]["id"]) if batches else None
    return jsonify(
        {
            "supported_apps": ALLOWED_SOURCE_APPS,
            "supported_formats": ["CSV", "XLSX", "PDF"],
            "privacy_notice": (
                "Statement Import Mode: Expense Tracker never requests UPI PINs, OTPs, CVVs, or banking passwords, "
                "and does not scrape payment apps. Bank account numbers are masked automatically."
            ),
            "history": batches,
            "latest_batch": latest_batch,
        }
    )


@upi_sync_api_bp.route("/upload", methods=["POST"])
@login_required
def upload_statement():
    file_obj = request.files.get("file")
    source_app = sanitize_text(request.form.get("source_app", "Google Pay"), 40)
    ai_consent = str(request.form.get("ai_consent", "0")).strip().lower() in ("1", "true", "yes", "on")

    if not file_obj or not file_obj.filename:
        return jsonify({"error": "Please select a CSV, XLSX, or PDF statement file to upload."}), 400

    file_bytes = file_obj.read()
    try:
        batch = create_import_preview(
            user_id=g.current_user["id"],
            file_bytes=file_bytes,
            filename=file_obj.filename,
            source_app=source_app,
            ai_consent=ai_consent,
        )
        return jsonify({"batch": batch, "message": "Statement parsed and analyzed. Review preview before importing."}), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@upi_sync_api_bp.route("/batches/<int:batch_id>", methods=["GET"])
@login_required
def batch_detail(batch_id: int):
    batch = get_batch_detail(g.current_user["id"], batch_id)
    if not batch:
        return jsonify({"error": "Import batch not found."}), 404
    return jsonify({"batch": batch})


@upi_sync_api_bp.route("/batches/<int:batch_id>/confirm", methods=["POST"])
@login_required
def confirm_batch(batch_id: int):
    data = request.get_json(silent=True) or {}
    decisions = data.get("decisions")
    if decisions is not None and not isinstance(decisions, list):
        return jsonify({"error": "Invalid decisions format."}), 400

    try:
        batch = confirm_import_batch(g.current_user["id"], batch_id, decisions=decisions)
        return jsonify(
            {
                "batch": batch,
                "message": f"Confirmed and imported {batch['imported_count']} transaction(s) into your ledger.",
            }
        )
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@upi_sync_api_bp.route("/batches/<int:batch_id>/cancel", methods=["POST"])
@login_required
def cancel_batch(batch_id: int):
    try:
        batch = cancel_import_batch(g.current_user["id"], batch_id)
        return jsonify({"batch": batch, "message": "Preview batch cancelled. No transactions were saved."})
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@upi_sync_api_bp.route("/sample-csv", methods=["GET"])
@login_required
def sample_csv():
    sample = (
        "Date,Description,Merchant,UPI Reference,Type,Amount\n"
        "2026-12-12,UPI/DR/434512890123/Swiggy/SBIN,Swiggy,434512890123,Debit,385.00\n"
        "2026-12-13,UPI/DR/434599112233/Uber India/HDFC,Uber,434599112233,Debit,240.00\n"
        "2026-12-14,UPI/CR/434688776655/Freelance UI Client,Client Payout,434688776655,Credit,8500.00\n"
        "2026-12-15,UPI/DR/434711223344/Netflix Plan/ICIC,Netflix,434711223344,Debit,499.00\n"
        "2026-12-16,UPI/DR/434855667788/Swiggy/SBIN,Swiggy,434855667788,Debit,410.00\n"
    )
    return Response(
        sample.encode("utf-8"),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="sample_upi_statement.csv"'},
    )
