import csv
import io
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from nexora.services.analytics_service import fetch_converted_transactions, get_budget_overview


def _period_bounds(period: str, reference: str | None = None) -> tuple[str, str, str]:
    now = datetime.now(timezone.utc).date()
    period = (period or "monthly").lower()

    if period == "weekly":
        start = (now - timedelta(days=6)).isoformat()
        end = now.isoformat()
        return "weekly", start, end

    if period == "annual":
        year = reference[:4] if reference and len(reference) >= 4 and reference[:4].isdigit() else str(now.year)
        return "annual", f"{year}-01-01", f"{year}-12-31"

    # Default: monthly
    if reference and len(reference) >= 7:
        month_key = reference[:7]
    else:
        month_key = now.strftime("%Y-%m")
    try:
        dt = datetime.strptime(month_key + "-01", "%Y-%m-%d").date()
    except ValueError:
        dt = now.replace(day=1)
        month_key = dt.strftime("%Y-%m")
    next_month = (dt.replace(day=28) + timedelta(days=4)).replace(day=1)
    end_dt = next_month - timedelta(days=1)
    return "monthly", dt.isoformat(), end_dt.isoformat()


def build_report(user_id: int, period: str = "monthly", reference: str | None = None) -> dict:
    p_type, start_date, end_date = _period_bounds(period, reference)
    transactions, currency, rates_info = fetch_converted_transactions(user_id)

    filtered = [t for t in transactions if start_date <= t["tx_date"] <= end_date]

    total_income = 0.0
    total_expense = 0.0
    cat_breakdown = defaultdict(float)
    pay_breakdown = defaultdict(float)

    for tx in filtered:
        if tx["tx_type"] == "income":
            total_income += tx["converted_amount"]
        else:
            total_expense += tx["converted_amount"]
            cat_breakdown[tx["category"]] += tx["converted_amount"]
            pay_breakdown[tx["payment_method"]] += tx["converted_amount"]

    net_savings = round(total_income - total_expense, 2)
    savings_rate = round((net_savings / total_income) * 100.0, 1) if total_income > 0 else 0.0

    month_key = start_date[:7]
    budgets = get_budget_overview(user_id, month_key, currency, rates_info["rates"], transactions)

    return {
        "period": p_type,
        "start_date": start_date,
        "end_date": end_date,
        "reporting_currency": currency,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rate_status_label": rates_info["status_label"],
        "summary": {
            "total_income": round(total_income, 2),
            "total_expenses": round(total_expense, 2),
            "net_savings": net_savings,
            "savings_rate": savings_rate,
            "transaction_count": len(filtered),
        },
        "category_breakdown": [
            {"category": k, "amount": round(v, 2)}
            for k, v in sorted(cat_breakdown.items(), key=lambda kv: kv[1], reverse=True)
        ],
        "payment_breakdown": [
            {"method": k, "amount": round(v, 2)}
            for k, v in sorted(pay_breakdown.items(), key=lambda kv: kv[1], reverse=True)
        ],
        "budgets": budgets["budgets"] if p_type == "monthly" else [],
        "transactions": filtered,
    }


def export_csv_bytes(report: dict) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    curr = report["reporting_currency"]

    writer.writerow(["EXPENSE TRACKER — Financial Intelligence Report"])
    writer.writerow(["Period", f"{report['period'].upper()} ({report['start_date']} to {report['end_date']})"])
    writer.writerow(["Reporting Currency", curr])
    writer.writerow(["Generated At (UTC)", report["generated_at"]])
    writer.writerow(["Exchange Rate Provenance", report["rate_status_label"]])
    writer.writerow([])
    writer.writerow(["Total Income", report["summary"]["total_income"], curr])
    writer.writerow(["Total Expenses", report["summary"]["total_expenses"], curr])
    writer.writerow(["Net Savings", report["summary"]["net_savings"], curr])
    writer.writerow(["Savings Rate (%)", report["summary"]["savings_rate"]])
    writer.writerow([])
    writer.writerow(
        [
            "ID",
            "Date",
            "Type",
            "Category",
            "Payment Method",
            "Original Amount",
            "Original Currency",
            f"Converted Amount ({curr})",
            "Notes",
        ]
    )
    for tx in report["transactions"]:
        writer.writerow(
            [
                tx["id"],
                tx["tx_date"],
                tx["tx_type"],
                tx["category"],
                tx["payment_method"],
                tx["original_amount"],
                tx["original_currency"],
                tx["converted_amount"],
                tx["notes"],
            ]
        )

    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def _pdf_escape(text: str) -> str:
    ascii_safe = text.encode("latin-1", errors="replace").decode("latin-1")
    return ascii_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def export_pdf_bytes(report: dict, user_name: str = "Account User") -> bytes:
    """Build a multi-page valid PDF 1.4 financial report using pure Python."""
    curr = report["reporting_currency"]
    s = report["summary"]

    lines: list[tuple[str, str, int]] = [
        ("B", f"EXPENSE TRACKER — FINANCIAL REPORT ({report['period'].upper()})", 15),
        ("N", f"Account Holder: {user_name}   |   Reporting Currency: {curr}", 10),
        ("N", f"Period: {report['start_date']} to {report['end_date']}   |   Generated: {report['generated_at']}", 9),
        ("N", f"Rates: {report['rate_status_label']}", 8),
        ("N", "-" * 92, 9),
        ("B", "EXECUTIVE SUMMARY", 12),
        ("N", f"Total Income:    {s['total_income']:,.2f} {curr}", 10),
        ("N", f"Total Expenses:  {s['total_expenses']:,.2f} {curr}", 10),
        ("N", f"Net Savings:     {s['net_savings']:,.2f} {curr}  (Savings Rate: {s['savings_rate']}%)", 10),
        ("N", f"Transactions:    {s['transaction_count']}", 10),
        ("N", "", 8),
        ("B", "EXPENSE BREAKDOWN BY CATEGORY", 12),
    ]

    if report["category_breakdown"]:
        for cat in report["category_breakdown"]:
            lines.append(("N", f"  - {cat['category']:<20} {cat['amount']:>14,.2f} {curr}", 9))
    else:
        lines.append(("N", "  No expenses recorded in this period.", 9))

    lines.append(("N", "", 8))
    lines.append(("B", "TRANSACTION LEDGER (NEWEST FIRST)", 12))
    lines.append(("B", f"{'DATE':<12} {'TYPE':<8} {'CATEGORY':<15} {'METHOD':<13} {'AMOUNT (' + curr + ')':>16}  NOTES", 8))
    lines.append(("N", "-" * 92, 8))

    if report["transactions"]:
        for tx in report["transactions"][:180]:
            note_short = (tx["notes"] or "-")[:28]
            row_txt = (
                f"{tx['tx_date']:<12} {tx['tx_type']:<8} {tx['category'][:14]:<15} "
                f"{tx['payment_method'][:12]:<13} {tx['converted_amount']:>16,.2f}  {note_short}"
            )
            lines.append(("N", row_txt, 8))
    else:
        lines.append(("N", "No transactions found for this period.", 9))

    # Paginate into A4 pages (595 x 842 pt)
    pages_streams: list[str] = []
    current_ops: list[str] = []
    y = 795

    def flush_page():
        nonlocal current_ops, y
        if current_ops:
            pages_streams.append("\n".join(current_ops))
        current_ops = []
        y = 795

    for style, text, size in lines:
        step = size + 5
        if y - step < 50:
            flush_page()
        font_name = "/F2" if style == "B" else "/F1"
        current_ops.append(f"BT {font_name} {size} Tf 45 {y} Td ({_pdf_escape(text)}) Tj ET")
        y -= step
    flush_page()

    # Assemble PDF objects
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    f1_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")
    f2_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold >>")

    page_ids = []
    pages_placeholder_id = len(objects) + 1 + len(pages_streams) * 2
    for stream_text in pages_streams:
        stream_bytes = stream_text.encode("latin-1", errors="replace")
        content_id = add_obj(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii") + stream_bytes + b"\nendstream"
        )
        page_id = add_obj(
            f"<< /Type /Page /Parent {pages_placeholder_id} 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 {f1_id} 0 R /F2 {f2_id} 0 R >> >> /Contents {content_id} 0 R >>".encode("ascii")
        )
        page_ids.append(page_id)

    kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
    pages_id = add_obj(f"<< /Type /Pages /Kids [ {kids_str} ] /Count {len(page_ids)} >>".encode("ascii"))
    catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii"))

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for idx, obj_body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{idx} 0 obj\n".encode("ascii"))
        out.write(obj_body)
        out.write(b"\nendobj\n")

    xref_pos = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.write(f"{off:010d} 00000 n \n".encode("ascii"))

    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return out.getvalue()
