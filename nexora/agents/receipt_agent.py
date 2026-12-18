import base64
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import requests
from flask import current_app, session

from nexora.agents.agent_audit import log_agent_step, start_agent_run, update_run_stage
from nexora.agents.agent_tools import execute_tool
from nexora.agents.expense_agent import infer_category_from_text

AGENT_NAME = "Receipt Intelligence Agent"

ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".txt"}

WINRT_OCR_PS = r"""
$ImgPath = $env:ET_OCR_IMG
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType=WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await($WinRtTask, $ResultType) {
    $netTask = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}

$bytes = [System.IO.File]::ReadAllBytes($ImgPath)
$mem = New-Object System.IO.MemoryStream(,$bytes)
$stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($mem)
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {
    $lang = New-Object Windows.Globalization.Language("en-US")
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
}
$ocrResult = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
foreach ($line in $ocrResult.Lines) {
    Write-Output $line.Text
}
$mem.Dispose()
"""


def _run_ocr_engine(image_bytes: bytes, ext: str) -> tuple[str, str]:
    """Extract raw text from receipt bytes using available OCR engines."""
    if ext == ".txt":
        return image_bytes.decode("utf-8", errors="replace"), "plain_text_reader"

    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        tmp.write(image_bytes)
        tmp_path = tmp.name

    try:
        # 1. Try pytesseract + Pillow if installed
        try:
            import pytesseract
            from PIL import Image

            txt = pytesseract.image_to_string(Image.open(tmp_path))
            if txt and txt.strip():
                return txt.strip(), "tesseract_ocr"
        except Exception:
            pass

        # 2. Try Windows native WinRT OCR on Windows
        if os.name == "nt":
            try:
                env = os.environ.copy()
                env["ET_OCR_IMG"] = tmp_path
                proc = subprocess.run(
                    ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", WINRT_OCR_PS],
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=15,
                )
                if proc.returncode == 0 and proc.stdout and proc.stdout.strip():
                    return proc.stdout.strip(), "windows_media_ocr"
            except Exception:
                pass

        # 3. Try Gemini multimodal OCR if API key is configured
        gemini_key = (session.get("custom_gemini_key") or current_app.config.get("GEMINI_API_KEY") or "").strip()
        if gemini_key:
            try:
                mime = f"image/{ext.lstrip('.').replace('jpg', 'jpeg')}"
                b64 = base64.b64encode(image_bytes).decode("ascii")
                model = current_app.config.get("NEXORA_AI_MODEL") or "gemini-2.5-flash"
                resp = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}",
                    json={
                        "contents": [
                            {
                                "parts": [
                                    {"text": "Extract all visible text from this receipt verbatim."},
                                    {"inlineData": {"mimeType": mime, "data": b64}},
                                ]
                            }
                        ]
                    },
                    timeout=15,
                )
                resp.raise_for_status()
                cands = resp.json().get("candidates") or []
                if cands:
                    parts = cands[0].get("content", {}).get("parts", [])
                    if parts and parts[0].get("text"):
                        return parts[0]["text"].strip(), f"gemini_vision_{model}"
            except Exception:
                pass
    finally:
        try:
            Path(tmp_path).unlink(missing_ok=True)
        except Exception:
            pass

    return "", "ocr_unavailable_or_unreadable"


def parse_receipt_text(raw_text: str) -> dict:
    """Parse merchant, total amount, currency, date, payment method, and category from OCR text."""
    lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()]

    # Merchant: first meaningful non-numeric header line
    merchant = "Scanned Merchant"
    for ln in lines[:5]:
        cleaned = re.sub(r"[^A-Za-z0-9 &'.-]", "", ln).strip()
        if len(cleaned) >= 3 and not re.match(r"^(tax\s*invoice|receipt|bill|gstin|date|time)", cleaned, re.I):
            merchant = cleaned[:80]
            break

    # Currency detection
    currency = "INR"
    if re.search(r"(\$|USD)", raw_text, re.I) and not re.search(r"(₹|INR|Rs\.?)", raw_text, re.I):
        currency = "USD"
    elif re.search(r"(€|EUR)", raw_text, re.I):
        currency = "EUR"
    elif re.search(r"(£|GBP)", raw_text, re.I):
        currency = "GBP"

    # Amount extraction: prefer lines with Total / Grand Total / Paid / Net Amount
    amount = None
    priority_re = re.compile(r"(?:grand\s*total|net\s*amount|total\s*payable|amount\s*paid|total)\D{0,15}(?:₹|rs\.?|inr|\$|€|£)?\s*([0-9][0-9,]*\.?[0-9]{0,2})", re.I)
    for ln in reversed(lines):
        m = priority_re.search(ln)
        if m:
            try:
                val = float(m.group(1).replace(",", ""))
                if val > 0:
                    amount = round(val, 2)
                    break
            except ValueError:
                pass

    if amount is None:
        curr_re = re.compile(r"(?:₹|rs\.?|inr|\$|€|£)\s*([0-9][0-9,]*\.?[0-9]{0,2})", re.I)
        candidates = []
        for ln in lines:
            for m in curr_re.finditer(ln):
                try:
                    val = float(m.group(1).replace(",", ""))
                    if 1 <= val <= 10_000_000:
                        candidates.append(val)
                except ValueError:
                    pass
        if candidates:
            amount = round(max(candidates), 2)

    # Date extraction
    tx_date = datetime.now().strftime("%Y-%m-%d")
    iso_m = re.search(r"\b(20\d{2})[-/](\d{1,2})[-/](\d{1,2})\b", raw_text)
    dmy_m = re.search(r"\b(\d{1,2})[-/](\d{1,2})[-/](20\d{2})\b", raw_text)
    mon_m = re.search(r"\b(\d{1,2})[\s-]+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[\s,-]+(20\d{2})\b", raw_text, re.I)
    if iso_m:
        try:
            tx_date = datetime(int(iso_m.group(1)), int(iso_m.group(2)), int(iso_m.group(3))).strftime("%Y-%m-%d")
        except ValueError:
            pass
    elif dmy_m:
        try:
            tx_date = datetime(int(dmy_m.group(3)), int(dmy_m.group(2)), int(dmy_m.group(1))).strftime("%Y-%m-%d")
        except ValueError:
            pass
    elif mon_m:
        try:
            tx_date = datetime.strptime(f"{mon_m.group(1)} {mon_m.group(2)[:3]} {mon_m.group(3)}", "%d %b %Y").strftime("%Y-%m-%d")
        except ValueError:
            pass

    # Payment method inference
    lower = raw_text.lower()
    payment_method = "UPI"
    if "credit" in lower:
        payment_method = "Credit Card"
    elif "debit" in lower:
        payment_method = "Debit Card"
    elif "cash" in lower:
        payment_method = "Cash"
    elif "net banking" in lower or "neft" in lower or "imps" in lower:
        payment_method = "Net Banking"

    suggested_category, cat_reason = infer_category_from_text(f"{merchant} {raw_text}")

    return {
        "merchant": merchant,
        "amount": amount,
        "currency": currency,
        "tx_date": tx_date,
        "payment_method": payment_method,
        "suggested_category": suggested_category,
        "category_reason": cat_reason,
    }


def process_receipt_upload(user_id: int, image_bytes: bytes, filename: str, override_text: str = "") -> dict:
    """Run Receipt Intelligence Agent with full audit trail; returns extracted fields for user verification."""
    ext = Path(filename or "receipt.png").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported receipt format '{ext}'. Allowed: PNG, JPG, JPEG, WEBP, BMP, TXT.")

    run_id = start_agent_run(user_id, "receipt_scan", f"Scan receipt '{filename}'", "ocr_pipeline")
    t0 = time.perf_counter()

    if override_text.strip():
        raw_text = override_text.strip()
        ocr_engine = "user_supplied_ocr_text"
    else:
        raw_text, ocr_engine = _run_ocr_engine(image_bytes, ext)

    dur = int((time.perf_counter() - t0) * 1000)
    log_agent_step(
        run_id, user_id, 1, AGENT_NAME,
        f"Extract text from receipt '{filename}'",
        "ocr_extract", {"filename": filename, "bytes": len(image_bytes)},
        {"ocr_engine": ocr_engine, "chars_extracted": len(raw_text)},
        "completed" if raw_text else "warning", dur,
    )

    parsed = parse_receipt_text(raw_text)
    log_agent_step(
        run_id, user_id, 2, AGENT_NAME,
        "Parse merchant, total amount, date, payment method, and infer category",
        "parse_receipt_fields", {"chars": len(raw_text)},
        parsed,
        "completed", 2,
    )

    timeline = [
        {"stage": "Request received", "status": "completed", "detail": f"Uploaded {filename}"},
        {"stage": "Analysing finances", "status": "completed", "detail": f"OCR engine: {ocr_engine}"},
        {"stage": "Agent execution", "status": "completed", "detail": f"Suggested category: {parsed['suggested_category']}"},
        {"stage": "User approval", "status": "pending", "detail": "Awaiting user verification before saving transaction."},
    ]
    update_run_stage(
        run_id, user_id, "User approval", timeline,
        status="awaiting_approval",
        summary=f"Extracted receipt from '{parsed['merchant']}' ({parsed['amount'] or 'amount needed'} {parsed['currency']}). Waiting for confirmation.",
    )

    return {
        "run_id": run_id,
        "filename": filename,
        "ocr_engine": ocr_engine,
        "raw_text": raw_text,
        "extracted": parsed,
        "requires_confirmation": True,
        "message": (
            "Review and confirm the extracted details below before saving to your ledger."
            if raw_text
            else "OCR could not read text cleanly from this image — please verify or enter the receipt fields manually below."
        ),
    }
