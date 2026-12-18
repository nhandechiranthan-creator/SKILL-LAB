from flask import Blueprint, Response, g, jsonify, request

from nexora.security import login_required
from nexora.services.report_service import build_report, export_csv_bytes, export_pdf_bytes

reports_api_bp = Blueprint("reports_api", __name__, url_prefix="/api/reports")


@reports_api_bp.route("", methods=["GET"])
@login_required
def get_report():
    period = (request.args.get("period") or "monthly").lower()
    if period not in ("weekly", "monthly", "annual"):
        return jsonify({"error": "Period must be weekly, monthly, or annual."}), 400
    ref = request.args.get("ref")
    report = build_report(g.current_user["id"], period=period, reference=ref)
    return jsonify(report)


@reports_api_bp.route("/export/csv", methods=["GET"])
@login_required
def export_csv():
    period = (request.args.get("period") or "monthly").lower()
    ref = request.args.get("ref")
    report = build_report(g.current_user["id"], period=period, reference=ref)
    csv_bytes = export_csv_bytes(report)
    filename = f"expense_tracker_{report['period']}_report_{report['start_date']}.csv"
    return Response(
        csv_bytes,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@reports_api_bp.route("/export/pdf", methods=["GET"])
@login_required
def export_pdf():
    period = (request.args.get("period") or "monthly").lower()
    ref = request.args.get("ref")
    report = build_report(g.current_user["id"], period=period, reference=ref)
    pdf_bytes = export_pdf_bytes(report, user_name=g.current_user["full_name"])
    filename = f"expense_tracker_{report['period']}_report_{report['start_date']}.pdf"
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
