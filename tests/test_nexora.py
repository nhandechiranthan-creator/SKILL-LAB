import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nexora import create_app


@pytest.fixture()
def app(tmp_path):
    db_file = tmp_path / "test_nexora.db"
    application = create_app(
        {
            "TESTING": True,
            "DB_PATH": str(db_file),
            "SECRET_KEY": "test-secret-key",
            "GEMINI_API_KEY": "",
            "OPENAI_API_KEY": "",
        }
    )
    yield application


@pytest.fixture()
def client(app):
    return app.test_client()


def _extract_csrf(client) -> str:
    res = client.get("/auth")
    assert res.status_code == 200
    m = re.search(r'<meta name="csrf-token" content="([^"]+)"', res.get_data(as_text=True))
    assert m, "CSRF meta tag missing on /auth"
    return m.group(1)


def _register_and_login(client, email="aarav@nexora.test", name="Aarav Sharma", password="Password123"):
    csrf = _extract_csrf(client)
    res = client.post(
        "/api/auth/register",
        json={
            "full_name": name,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == 201, res.get_json()
    return res.get_json()["csrf_token"]


def test_landing_and_protected_routes(client):
    landing = client.get("/")
    assert landing.status_code == 200
    html = landing.get_data(as_text=True)
    assert "EXPENSE TRACKER" in html
    assert "Track Smarter. Spend Better. Live Financially Free." in html
    assert "NEXORA" not in html

    auth_html = client.get("/auth").get_data(as_text=True)
    assert "EXPENSE TRACKER" in auth_html
    assert "NEXORA" not in auth_html

    # Unauthenticated API and app access must be blocked
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/agents/centre").status_code == 401
    app_redirect = client.get("/app")
    assert app_redirect.status_code == 302


def test_auth_csrf_validation_and_user_isolation(app):
    c1 = app.test_client()
    c2 = app.test_client()

    # Missing CSRF rejected
    no_csrf = c1.post("/api/auth/register", json={"full_name": "A", "email": "x@y.com", "password": "Password1", "confirm_password": "Password1"})
    assert no_csrf.status_code == 403

    csrf1 = _register_and_login(c1, email="user1@nexora.test", name="User One")
    csrf2 = _register_and_login(c2, email="user2@nexora.test", name="User Two")

    # User 1 adds a transaction
    tx_res = c1.post(
        "/api/transactions",
        json={
            "tx_type": "expense",
            "amount": 1250,
            "currency": "INR",
            "category": "Food",
            "payment_method": "UPI",
            "tx_date": "2026-12-10",
            "notes": "Private Lunch",
        },
        headers={"X-CSRF-Token": csrf1},
    )
    assert tx_res.status_code == 201
    tx_id = tx_res.get_json()["id"]

    # User 2 must see 0 transactions and cannot modify/delete User 1's transaction
    u2_list = c2.get("/api/transactions").get_json()
    assert u2_list["count"] == 0
    assert c2.delete(f"/api/transactions/{tx_id}", headers={"X-CSRF-Token": csrf2}).status_code == 404


def test_full_platform_workflows(client):
    csrf = _register_and_login(client)

    # 1. Clean empty initial state (no fake data)
    dash_empty = client.get("/api/dashboard").get_json()
    assert dash_empty["kpis"]["transaction_count"] == 0
    assert dash_empty["kpis"]["current_balance"] == 0.0

    # 2. Load explicit demo portfolio
    demo_res = client.post("/api/settings/demo/load", headers={"X-CSRF-Token": csrf})
    assert demo_res.status_code == 200
    assert demo_res.get_json()["inserted_transactions"] > 20

    # 3. Transaction CRUD + search/filter
    add_tx = client.post(
        "/api/transactions",
        json={
            "tx_type": "expense",
            "amount": 50,
            "currency": "USD",
            "category": "Education",
            "payment_method": "Credit Card",
            "tx_date": "2026-12-15",
            "notes": "Python Course USD",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert add_tx.status_code == 201
    tx_id = add_tx.get_json()["id"]

    search_res = client.get("/api/transactions?search=Python+Course").get_json()
    assert search_res["count"] == 1
    assert search_res["transactions"][0]["original_currency"] == "USD"
    assert search_res["transactions"][0]["original_amount"] == 50.0

    upd_res = client.put(
        f"/api/transactions/{tx_id}",
        json={
            "tx_type": "expense",
            "amount": 60,
            "currency": "USD",
            "category": "Education",
            "payment_method": "Debit Card",
            "tx_date": "2026-12-15",
            "notes": "Python Course Updated",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert upd_res.status_code == 200

    # 4. Dashboard KPIs & Currency Preference Switch
    dash_inr = client.get("/api/dashboard").get_json()
    assert dash_inr["reporting_currency"] == "INR"
    assert dash_inr["kpis"]["total_income"] > 0

    pref_res = client.put("/api/currency/preference", json={"currency": "USD"}, headers={"X-CSRF-Token": csrf})
    assert pref_res.status_code == 200
    dash_usd = client.get("/api/dashboard").get_json()
    assert dash_usd["reporting_currency"] == "USD"
    assert dash_usd["kpis"]["total_income"] < dash_inr["kpis"]["total_income"]

    # Switch back to INR
    client.put("/api/currency/preference", json={"currency": "INR"}, headers={"X-CSRF-Token": csrf})

    # 5. Currency Converter
    conv = client.post(
        "/api/currency/convert",
        json={"amount": 1000, "from_currency": "INR", "to_currency": "EUR"},
        headers={"X-CSRF-Token": csrf},
    )
    assert conv.status_code == 200
    assert conv.get_json()["converted_amount"] > 0
    assert "fetched_at" in conv.get_json()

    # 6. Future Wallet + Scenarios
    fw = client.post(
        "/api/future-wallet",
        json={"daily_saving": 100, "spending_cut_pct": 10, "goal_target": 50000, "goal_current": 5000},
        headers={"X-CSRF-Token": csrf},
    )
    assert fw.status_code == 200
    fw_data = fw.get_json()
    assert fw_data["is_estimate"] is True
    assert fw_data["outcomes"]["extra_365"] >= 36500

    # 7. Invisible Money Detector & Spending DNA
    inv = client.get("/api/invisible-money").get_json()
    assert inv["has_data"] is True
    assert len(inv["insights"]) >= 1
    assert len(inv["insights"][0]["supporting_transactions"]) >= 1

    dna = client.get("/api/spending-dna").get_json()
    assert dna["has_sufficient_data"] is True
    assert dna["profile_name"] in {"Smart Saver", "Travel Explorer", "Food Enthusiast", "Digital Shopper", "Balanced Spender"}

    # 8. Financial Time Machine & Stress Test
    tm = client.post(
        "/api/time-machine",
        json={"shopping_cut_pct": 30, "extra_monthly_save": 3000, "daily_spend_cut": 100},
        headers={"X-CSRF-Token": csrf},
    )
    assert tm.status_code == 200
    assert len(tm.get_json()["scenarios"]) == 4

    st = client.post(
        "/api/stress-test",
        json={"expense_surge_pct": 20, "income_drop_pct": 10, "unexpected_expense": 5000},
        headers={"X-CSRF-Token": csrf},
    )
    assert st.status_code == 200
    assert "severity" in st.get_json()["results"]

    # 9. Savings Missions & Contribute
    goal_res = client.post(
        "/api/goals",
        json={"title": "Test Laptop", "goal_type": "Laptop", "target_amount": 80000, "current_amount": 20000, "monthly_contribution": 10000, "currency": "INR"},
        headers={"X-CSRF-Token": csrf},
    )
    assert goal_res.status_code == 201
    gid = goal_res.get_json()["id"]
    assert client.post(f"/api/goals/{gid}/contribute", json={"amount": 5000, "currency": "INR"}, headers={"X-CSRF-Token": csrf}).status_code == 200

    # 10. AI Assistant (Deterministic rule-based without API key)
    ai_res = client.post("/api/ai/ask", json={"question": "Where did my money go?"}, headers={"X-CSRF-Token": csrf})
    assert ai_res.status_code == 200
    assert ai_res.get_json()["engine_mode"] == "rule_based"
    assert "INR" in ai_res.get_json()["answer"]

    # 11. Reports (JSON, CSV, PDF)
    rep_json = client.get("/api/reports?period=monthly")
    assert rep_json.status_code == 200
    rep_csv = client.get("/api/reports/export/csv?period=monthly")
    assert rep_csv.status_code == 200
    assert b"EXPENSE TRACKER" in rep_csv.data

    rep_pdf = client.get("/api/reports/export/pdf?period=monthly")
    assert rep_pdf.status_code == 200
    assert rep_pdf.data.startswith(b"%PDF-1.4")
    assert b"%%EOF" in rep_pdf.data

    # Weekly & Annual reports
    assert client.get("/api/reports?period=weekly").status_code == 200
    assert client.get("/api/reports?period=annual&ref=2026").status_code == 200

    # 12. Budgets CRUD & alerts
    b_res = client.post(
        "/api/budgets",
        json={"category": "Food", "month_key": "2026-12", "limit_amount": 500, "currency": "INR"},
        headers={"X-CSRF-Token": csrf},
    )
    assert b_res.status_code == 201
    b_list = client.get("/api/budgets?month=2026-12").get_json()
    assert len(b_list["budgets"]) >= 1

    # 13. Saved financial scenarios CRUD
    sc_res = client.post(
        "/api/scenarios",
        json={"scenario_type": "future_wallet", "name": "Save 200 Daily", "params": {"daily_saving": 200}},
        headers={"X-CSRF-Token": csrf},
    )
    assert sc_res.status_code == 201
    sc_id = sc_res.get_json()["id"]
    assert client.delete(f"/api/scenarios/{sc_id}", headers={"X-CSRF-Token": csrf}).status_code == 200

    # 14. Settings profile, password update & demo clear
    assert client.put("/api/settings/profile", json={"full_name": "Aarav N."}, headers={"X-CSRF-Token": csrf}).status_code == 200
    assert client.post("/api/settings/demo/clear", headers={"X-CSRF-Token": csrf}).status_code == 200

    # 15. Verify all static assets & /app HTML shell serve cleanly
    app_res = client.get("/app")
    assert app_res.status_code == 200
    app_html = app_res.get_data(as_text=True)
    assert "EXPENSE TRACKER" in app_html
    assert "Financial Autopilot" in app_html
    assert "AI Agent Centre" in app_html
    assert "Receipt Scanner" in app_html
    assert "Smart UPI Sync" in app_html
    for asset in [
        "/static/css/nexora.css",
        "/static/css/landing.css",
        "/static/js/landing.js",
        "/static/js/auth.js",
        "/static/js/api.js",
        "/static/js/charts.js",
        "/static/js/app.js",
        "/static/js/modules/views_core.js",
        "/static/js/modules/views_intelligence.js",
        "/static/js/modules/views_planning.js",
        "/static/js/modules/views_agents.js",
        "/static/js/modules/views_upi_sync.js",
    ]:
        assert client.get(asset).status_code == 200, f"Static asset missing: {asset}"


def test_agentic_autopilot_approvals_isolation_and_receipt_ocr(app, tmp_path):
    from nexora.agents.agent_tools import execute_tool

    c1 = app.test_client()
    c2 = app.test_client()
    csrf1 = _register_and_login(c1, email="agent1@et.test", name="Agent User 1")
    csrf2 = _register_and_login(c2, email="agent2@et.test", name="Agent User 2")

    # Seed realistic data for User 1
    assert c1.post("/api/settings/demo/load", headers={"X-CSRF-Token": csrf1}).status_code == 200

    # Least-privilege tool safety test
    with app.app_context():
        with pytest.raises(PermissionError):
            execute_tool("Subscription Detective", "create_proposal", 1, {})

    # 1. Financial Autopilot run ("I want to save ₹15,000 in five months.")
    ap_res = c1.post(
        "/api/agents/autopilot",
        json={"request": "I want to save ₹15,000 in five months."},
        headers={"X-CSRF-Token": csrf1},
    )
    assert ap_res.status_code == 200
    ap_data = ap_res.get_json()
    run = ap_data["run"]
    assert run["status"] == "awaiting_approval"
    assert len(run["steps"]) >= 4
    assert len(run["proposals"]) >= 1
    stages = [t["stage"] for t in run["timeline"]]
    assert "Request received" in stages and "Verification" in stages and "User approval" in stages

    goals_before = len(c1.get("/api/goals").get_json()["goals"])

    # User 2 isolation check on runs & proposals
    prop_id = run["proposals"][0]["id"]
    assert c2.get(f"/api/agents/runs/{run['id']}").status_code == 404
    assert c2.post(f"/api/agents/proposals/{prop_id}/resolve", json={"decision": "approve"}, headers={"X-CSRF-Token": csrf2}).status_code == 404

    # Approve first proposal (create_goal) and verify DB changed ONLY after approval
    for p in run["proposals"]:
        decision = "approve" if p["action_type"] == "create_goal" else "reject"
        res_p = c1.post(
            f"/api/agents/proposals/{p['id']}/resolve",
            json={"decision": decision},
            headers={"X-CSRF-Token": csrf1},
        )
        assert res_p.status_code == 200

    goals_after = len(c1.get("/api/goals").get_json()["goals"])
    assert goals_after == goals_before + 1

    # Run timeline must now be Completed
    run_after = c1.get(f"/api/agents/runs/{run['id']}").get_json()["run"]
    assert run_after["status"] == "completed"
    assert run_after["timeline_stage"] == "Completed"

    # 2. Orchestrated AI Assistant question
    ai_plan = c1.post("/api/ai/ask", json={"question": "Create a plan to save ₹5,000."}, headers={"X-CSRF-Token": csrf1})
    assert ai_plan.status_code == 200
    assert ai_plan.get_json()["orchestrated_run"] is not None

    # 3. Receipt Intelligence Agent (OCR extraction + explicit confirmation)
    import io
    import subprocess

    receipt_img = tmp_path / "sample_receipt.png"
    ps_gen = f"""
    Add-Type -AssemblyName System.Drawing
    $bmp = New-Object System.Drawing.Bitmap 520, 260
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.Clear([System.Drawing.Color]::White)
    $font = New-Object System.Drawing.Font("Arial", 16, [System.Drawing.FontStyle]::Bold)
    $brush = [System.Drawing.Brushes]::Black
    $g.DrawString("Swiggy Food Delivery", $font, $brush, 20, 20)
    $g.DrawString("Date: 2026-12-16", $font, $brush, 20, 70)
    $g.DrawString("Paid via UPI", $font, $brush, 20, 120)
    $g.DrawString("Grand Total: Rs. 645.50", $font, $brush, 20, 170)
    $bmp.Save('{str(receipt_img)}', [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose()
    $bmp.Dispose()
    """
    subprocess.run(["powershell", "-NoProfile", "-Command", ps_gen], check=True)

    tx_before = c1.get("/api/transactions").get_json()["count"]
    with open(receipt_img, "rb") as fh:
        scan_res = c1.post(
            "/api/agents/receipt/scan",
            data={"file": (fh, "sample_receipt.png")},
            headers={"X-CSRF-Token": csrf1},
            content_type="multipart/form-data",
        )
    assert scan_res.status_code == 200
    scan_json = scan_res.get_json()
    assert scan_json["extracted"]["amount"] == 645.50
    assert scan_json["extracted"]["suggested_category"] == "Food"
    assert scan_json["extracted"]["tx_date"] == "2026-12-16"

    # Must NOT be saved prior to user confirmation
    assert c1.get("/api/transactions").get_json()["count"] == tx_before

    # Confirm receipt -> saved to transactions
    conf_res = c1.post(
        "/api/agents/receipt/confirm",
        json={
            "run_id": scan_json["run_id"],
            "notes": scan_json["extracted"]["merchant"],
            "amount": scan_json["extracted"]["amount"],
            "currency": "INR",
            "category": scan_json["extracted"]["suggested_category"],
            "payment_method": scan_json["extracted"]["payment_method"],
            "tx_date": scan_json["extracted"]["tx_date"],
        },
        headers={"X-CSRF-Token": csrf1},
    )
    assert conf_res.status_code == 201
    assert c1.get("/api/transactions").get_json()["count"] == tx_before + 1


def _build_minimal_xlsx_bytes(rows: list[list[str]]) -> bytes:
    import io
    import zipfile
    from xml.sax.saxutils import escape

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>",
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        row_xml = []
        for r_idx, row in enumerate(rows, start=1):
            cells = []
            for c_idx, val in enumerate(row):
                col_letter = chr(ord("A") + c_idx)
                cells.append(f'<c r="{col_letter}{r_idx}" t="inlineStr"><is><t>{escape(str(val))}</t></is></c>')
            row_xml.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{"".join(row_xml)}</sheetData></worksheet>',
        )
    return buf.getvalue()


def _build_minimal_pdf_bytes(lines: list[str]) -> bytes:
    return _build_multipage_pdf_bytes([lines])


def test_smart_upi_sync_csv_xlsx_pdf_duplicates_security_and_isolation(app):
    import io

    c1 = app.test_client()
    c2 = app.test_client()
    csrf1 = _register_and_login(c1, email="upi1@et.test", name="UPI User 1")
    csrf2 = _register_and_login(c2, email="upi2@et.test", name="UPI User 2")

    # Reject unauthenticated overview access
    assert app.test_client().get("/api/upi-sync/overview").status_code == 401

    # Reject sensitive credential columns (UPI PIN / OTP)
    bad_csv = b"Date,Description,UPI PIN,Amount\n2026-12-10,Swiggy,1234,350\n"
    bad_res = c1.post(
        "/api/upi-sync/upload",
        data={"source_app": "Google Pay", "file": (io.BytesIO(bad_csv), "bad.csv")},
        headers={"X-CSRF-Token": csrf1},
        content_type="multipart/form-data",
    )
    assert bad_res.status_code == 400
    assert "credential" in bad_res.get_json()["error"].lower()

    # 1. CSV Upload with formula injection & bank account masking check
    csv_bytes = (
        "Date,Description,Merchant,UPI Reference,Type,Amount\n"
        "12/12/2026,=CMD() UPI/DR/112233445566/Swiggy A/C 12345678901234,Swiggy,112233445566,Debit,450.00\n"
        "13/12/2026,UPI/DR/223344556677/Uber Ride,Uber,223344556677,Debit,220.00\n"
        "14/12/2026,UPI/CR/334455667788/Freelance Client,Client,334455667788,Credit,10000.00\n"
        "15/12/2026,UPI/DR/445566778899/Swiggy Lunch,Swiggy,445566778899,Debit,350.00\n"
    ).encode("utf-8")

    up_csv = c1.post(
        "/api/upi-sync/upload",
        data={"source_app": "Google Pay", "ai_consent": "0", "file": (io.BytesIO(csv_bytes), "gpay.csv")},
        headers={"X-CSRF-Token": csrf1},
        content_type="multipart/form-data",
    )
    assert up_csv.status_code == 201, up_csv.get_json()
    batch = up_csv.get_json()["batch"]
    assert batch["status"] == "preview"
    assert batch["total_detected"] == 4
    assert batch["debit_count"] == 3
    assert batch["credit_count"] == 1
    assert batch["duplicate_count"] == 0
    assert batch["items"][0]["suggested_category"] == "Food"
    assert batch["items"][1]["suggested_category"] == "Transportation"
    assert batch["items"][2]["suggested_category"] == "Freelance"
    # Verify formula prefix & account number masking
    assert batch["items"][0]["description"].startswith("'")
    assert "12345678901234" not in batch["items"][0]["description"]
    assert "1234" in batch["items"][0]["description"]

    # Transactions must NOT be saved until confirmed
    assert c1.get("/api/transactions").get_json()["count"] == 0

    # User isolation: User 2 cannot view or confirm User 1's batch
    assert c2.get(f"/api/upi-sync/batches/{batch['id']}").status_code == 404
    assert c2.post(f"/api/upi-sync/batches/{batch['id']}/confirm", json={}, headers={"X-CSRF-Token": csrf2}).status_code == 404

    # User overrides category on row 4 and confirms batch
    decisions = [
        {"id": it["id"], "decision": "import", "chosen_category": "Entertainment" if it["row_index"] == 4 else it["chosen_category"]}
        for it in batch["items"]
    ]
    conf = c1.post(
        f"/api/upi-sync/batches/{batch['id']}/confirm",
        json={"decisions": decisions},
        headers={"X-CSRF-Token": csrf1},
    )
    assert conf.status_code == 200
    assert conf.get_json()["batch"]["imported_count"] == 4

    # Dashboard & Autopilot reflect confirmed transactions
    dash = c1.get("/api/dashboard").get_json()
    assert dash["kpis"]["total_income"] == 10000.0
    assert dash["kpis"]["total_expenses"] == 1020.0
    assert dash["kpis"]["current_balance"] == 8980.0

    # 2. XLSX Upload with repeated reference -> Duplicate detection must flag existing UTR
    xlsx_bytes = _build_minimal_xlsx_bytes(
        [
            ["Date", "Description", "Reference", "Debit", "Credit"],
            ["2026-12-12", "Swiggy Order", "112233445566", "450.00", ""],
            ["2026-12-16", "Netflix Subscription", "556677889900", "499.00", ""],
        ]
    )
    up_xlsx = c1.post(
        "/api/upi-sync/upload",
        data={"source_app": "PhonePe", "file": (io.BytesIO(xlsx_bytes), "phonepe.xlsx")},
        headers={"X-CSRF-Token": csrf1},
        content_type="multipart/form-data",
    )
    assert up_xlsx.status_code == 201, up_xlsx.get_json()
    xlsx_batch = up_xlsx.get_json()["batch"]
    assert xlsx_batch["duplicate_count"] == 1
    assert xlsx_batch["items"][0]["is_duplicate"] == 1
    assert xlsx_batch["items"][0]["decision"] == "skip"
    assert xlsx_batch["items"][1]["is_duplicate"] == 0
    assert xlsx_batch["items"][1]["suggested_category"] == "Subscriptions"

    # Confirming XLSX skips duplicate row 1 and imports only row 2
    conf_xlsx = c1.post(
        f"/api/upi-sync/batches/{xlsx_batch['id']}/confirm",
        json={},
        headers={"X-CSRF-Token": csrf1},
    )
    assert conf_xlsx.status_code == 200
    assert conf_xlsx.get_json()["batch"]["imported_count"] == 1

    # 3. PDF Statement Upload
    pdf_bytes = _build_minimal_pdf_bytes(
        [
            "2026-12-17 UPI/DR/998877665544/Apollo Pharmacy Rs. 310.00 DR",
            "2026-12-17 UPI/CR/887766554433/Cashback Refund Rs. 50.00 CR",
        ]
    )
    up_pdf = c1.post(
        "/api/upi-sync/upload",
        data={"source_app": "Bank Statement", "file": (io.BytesIO(pdf_bytes), "bank_stmt.pdf")},
        headers={"X-CSRF-Token": csrf1},
        content_type="multipart/form-data",
    )
    assert up_pdf.status_code == 201, up_pdf.get_json()
    pdf_batch = up_pdf.get_json()["batch"]
    assert pdf_batch["total_detected"] == 2
    assert pdf_batch["items"][0]["suggested_category"] == "Healthcare"
    assert pdf_batch["items"][1]["tx_type"] == "income"

    # Cancel PDF preview -> zero transactions added
    tx_count_before_cancel = c1.get("/api/transactions").get_json()["count"]
    cancel_res = c1.post(
        f"/api/upi-sync/batches/{pdf_batch['id']}/cancel",
        json={},
        headers={"X-CSRF-Token": csrf1},
    )
    assert cancel_res.status_code == 200
    assert c1.get("/api/transactions").get_json()["count"] == tx_count_before_cancel


def _build_multipage_pdf_bytes(pages_lines: list[list[str]]) -> bytes:
    import zlib

    # Objects: 1=Catalog, 2=Pages, 3=Font, then pairs of (Page, Content)
    page_ids = []
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",  # placeholder for Pages
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for lines in pages_lines:
        ops = ["BT /F1 10 Tf 40 760 Td"]
        for idx, ln in enumerate(lines):
            safe = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            if idx > 0:
                ops.append("0 -16 Td")
            ops.append(f"({safe}) Tj")
        ops.append("ET")
        stream = zlib.compress("\n".join(ops).encode("latin-1"))
        page_obj_id = len(objects) + 1
        content_obj_id = len(objects) + 2
        page_ids.append(page_obj_id)
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_obj_id} 0 R >>".encode("ascii")
        )
        objects.append(
            f"<< /Length {len(stream)} /Filter /FlateDecode >>\nstream\n".encode("ascii") + stream + b"\nendstream"
        )

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[1] = f"<< /Type /Pages /Kids [ {kids} ] /Count {len(page_ids)} >>".encode("ascii")

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)


def test_paytm_pdf_multiline_page_breaks_malformed_and_error_handling(app):
    import io

    c1 = app.test_client()
    csrf1 = _register_and_login(c1, email="paytm@et.test", name="Paytm Tester")

    # 1. Multipage Paytm-style statement with multiline blocks, page break mid-transaction, balance text, and 1 malformed row
    paytm_pdf = _build_multipage_pdf_bytes(
        [
            [
                "Paytm Payments Bank",
                "Statement Period: 01 Dec 2026 - 17 Dec 2026",
                "Date & Time Transaction Details Amount",
                "Dec 16, 2026 08:42 PM",
                "Paid to Swiggy - Rs.450.00",
                "UPI Ref No: 435198234512",
                "Bal: Rs. 14,550.00",
                "15 Dec, 2026",
                "Received from Rahul Sharma + Rs.2,500.00",
            ],
            [
                "Page 2 of 2",
                "Date & Time Transaction Details Amount",
                "UPI Ref No: 435198234599",  # continuation line across page break!
                "14 Dec '26 Paid to Uber India - Rs.180.50",
                "UPI Ref No: 435198234600",
                "Dec 13, 2026 Paid to MissingAmountTest",  # malformed row (no amount)
            ],
        ]
    )

    up = c1.post(
        "/api/upi-sync/upload",
        data={"source_app": "Paytm", "file": (io.BytesIO(paytm_pdf), "paytm_statement.pdf")},
        headers={"X-CSRF-Token": csrf1},
        content_type="multipart/form-data",
    )
    assert up.status_code == 201, up.get_json()
    batch = up.get_json()["batch"]
    assert batch["total_detected"] == 3
    assert batch["debit_count"] == 2
    assert batch["credit_count"] == 1
    assert batch["analytics"]["page_count"] == 2
    # Page-specific warning for the malformed row on Page 2
    assert any("Page 2" in w for w in batch["analytics"]["extraction_warnings"])

    r1, r2, r3 = batch["items"]
    assert r1["tx_date"] == "2026-12-16"
    assert r1["amount"] == 450.0
    assert r1["tx_type"] == "expense"
    assert r1["merchant"] == "Swiggy"
    assert r1["suggested_category"] == "Food"
    assert r1["tx_reference"] == "435198234512"

    # Cross-page continuation attached UPI Ref No to Dec 15 transaction!
    assert r2["tx_date"] == "2026-12-15"
    assert r2["amount"] == 2500.0
    assert r2["tx_type"] == "income"
    assert r2["tx_reference"] == "435198234599"

    assert r3["tx_date"] == "2026-12-14"
    assert r3["amount"] == 180.5
    assert r3["suggested_category"] == "Transportation"

    # Confirm batch into ledger
    conf = c1.post(
        f"/api/upi-sync/batches/{batch['id']}/confirm",
        json={},
        headers={"X-CSRF-Token": csrf1},
    )
    assert conf.status_code == 200
    assert conf.get_json()["batch"]["imported_count"] == 3

    # 2. Re-upload same Paytm PDF -> all 3 flagged as duplicates
    up_dup = c1.post(
        "/api/upi-sync/upload",
        data={"source_app": "Paytm", "file": (io.BytesIO(paytm_pdf), "paytm_statement.pdf")},
        headers={"X-CSRF-Token": csrf1},
        content_type="multipart/form-data",
    )
    assert up_dup.status_code == 201
    assert up_dup.get_json()["batch"]["duplicate_count"] == 3

    # 3. Scanned / image-only PDF detection
    scanned_pdf = (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /Resources << /XObject << /Im1 4 0 R >> >> /MediaBox [0 0 595 842] >> endobj\n"
        b"4 0 obj << /Type /XObject /Subtype /Image /Width 10 /Height 10 /BitsPerComponent 8 /ColorSpace /DeviceGray /Length 10 >>\n"
        b"stream\n0123456789\nendstream endobj\n%%EOF\n"
    )
    scan_err = c1.post(
        "/api/upi-sync/upload",
        data={"source_app": "Paytm", "file": (io.BytesIO(scanned_pdf), "scanned.pdf")},
        headers={"X-CSRF-Token": csrf1},
        content_type="multipart/form-data",
    )
    assert scan_err.status_code == 400
    assert "ocr" in scan_err.get_json()["error"].lower()

    # 4. Password-protected / encrypted PDF detection (real encrypted PDF via pypdf)
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    writer.encrypt("secret123")
    enc_buf = io.BytesIO()
    writer.write(enc_buf)
    enc_pdf = enc_buf.getvalue()
    enc_err = c1.post(
        "/api/upi-sync/upload",
        data={"source_app": "Paytm", "file": (io.BytesIO(enc_pdf), "locked.pdf")},
        headers={"X-CSRF-Token": csrf1},
        content_type="multipart/form-data",
    )
    assert enc_err.status_code == 400
    assert "password-protected" in enc_err.get_json()["error"].lower()
