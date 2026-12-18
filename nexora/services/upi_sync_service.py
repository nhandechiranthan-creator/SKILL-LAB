import csv
from collections import Counter
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import re
import time
import xml.etree.ElementTree as ET
import zipfile

from flask import current_app

from nexora.agents.agent_audit import log_agent_step, start_agent_run, update_run_stage
from nexora.agents.agent_memory import save_memory
from nexora.agents.expense_agent import analyze_imported_batch
from nexora.db import get_db
from nexora.security import sanitize_text, validate_iso_date

ALLOWED_SOURCE_APPS = [
    "Google Pay",
    "PhonePe",
    "Paytm",
    "Other UPI",
    "Bank Statement",
]

ALLOWED_FORMATS = {".csv", ".xlsx", ".pdf"}
MAX_STATEMENT_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_ROWS_PER_STATEMENT = 1500
MAX_XLSX_XML_BYTES = 15 * 1024 * 1024

ACCOUNT_NUMBER_RE = re.compile(r"\b(\d{5,14})(\d{4})\b")
UPI_REF_RE = re.compile(r"\b(?:UTR|UPI\s*REF|REF(?:\s*NO)?|TXN\s*ID|RRN)[:\s#-]*([A-Z0-9]{6,24})\b", re.I)
STANDALONE_UTR_RE = re.compile(r"\b(\d{12})\b")
SENSITIVE_HEADER_RE = re.compile(r"\b(upi\s*pin|atm\s*pin|otp|cvv|password|mpin)\b", re.I)


def _neutralize_formula_and_mask(text: str, max_len: int = 220) -> str:
    """Prevent spreadsheet formula injection and mask full bank account numbers."""
    val = sanitize_text(str(text or ""), max_len)
    if val.startswith(("=", "+", "-", "@", "\t", "\r")):
        val = "'" + val
    # Mask long numeric strings (9-18 digits) that look like bank account numbers unless prefixed as UTR/Ref
    def _mask_match(m: re.Match) -> str:
        full = m.group(0)
        if len(full) == 12:
            # 12-digit numbers in UPI narration are commonly UTRs, keep last 4 masked only if >12 digits
            return full
        return "X" * len(m.group(1)) + m.group(2)

    val = ACCOUNT_NUMBER_RE.sub(_mask_match, val)
    return val


def _parse_date(raw: str) -> str | None:
    s = str(raw or "").strip()
    if not s:
        return None
    # Excel serial date support
    if re.fullmatch(r"\d{5}(?:\.\d+)?", s):
        serial = int(float(s))
        if 30000 <= serial <= 70000:
            base = datetime(1899, 12, 30)
            return (base + timedelta(days=serial)).strftime("%Y-%m-%d")

    # Strip trailing time & commas/apostrophes common in Paytm statements (e.g. "Dec 16, 2026 08:42 PM", "16 Dec '26")
    s = re.sub(r"[,|]\s*\d{1,2}:\d{2}(:\d{2})?(\s*[APMapm]{2})?$", "", s).strip()
    s = re.sub(r"\s+(?:at\s+)?\d{1,2}:\d{2}(:\d{2})?(\s*[APMapm]{2})?$", "", s, flags=re.I).strip()
    s = re.sub(r"\s*['\u2018\u2019]\s*(\d{2})\b", r" 20\1", s)
    s = re.sub(r"\s+", " ", s.replace(",", " ")).strip()

    for fmt in (
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d/%m/%y",
        "%d-%m-%y",
        "%d %b %Y",
        "%d-%b-%Y",
        "%d %b %y",
        "%d-%b-%y",
        "%d %B %Y",
        "%b %d %Y",
        "%B %d %Y",
        "%b %d %y",
        "%m/%d/%Y",
        "%Y/%m/%d",
    ):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _parse_amount(raw: str | float | int | None) -> float | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s or s in ("-", "--", "N/A", "NA", "nil"):
        return None
    s = re.sub(r"[₹$,\s]|INR|Rs\.?", "", s, flags=re.I)
    s = s.replace("(", "-").replace(")", "")
    try:
        val = float(s)
        return round(val, 2)
    except ValueError:
        return None


def _extract_merchant_and_ref(description: str, explicit_merchant: str = "", explicit_ref: str = "") -> tuple[str, str]:
    desc = _neutralize_formula_and_mask(description, 220)
    ref = sanitize_text(explicit_ref, 40)
    if not ref:
        m = UPI_REF_RE.search(desc)
        if m:
            ref = m.group(1).upper()
        else:
            m2 = STANDALONE_UTR_RE.search(desc)
            if m2:
                ref = m2.group(1)

    merchant = _neutralize_formula_and_mask(explicit_merchant, 80)
    if not merchant:
        # Paytm / PhonePe / GPay patterns: "Paid to Swiggy", "Received from Rahul", "Money sent to Zomato"
        paid_m = re.search(
            r"(?:paid\s+to|money\s+sent\s+to|sent\s+to|transfer\s+to|payment\s+to|received\s+from|money\s+received\s+from|refund\s+from)\s+([A-Za-z0-9 &'.@_-]{2,55})",
            desc,
            re.I,
        )
        if paid_m:
            cand = paid_m.group(1)
            cand = re.split(r"\b(?:UPI|Ref|Order|Tag|Paid\s+from|Received\s+in|A/c|Rs\.?|INR)\b|[-|+]\s*(?:₹|Rs)", cand, maxsplit=1, flags=re.I)[0].strip(" -|:,")
            if len(cand) >= 2:
                merchant = cand[:80]

    if not merchant:
        # Common Indian bank UPI narration patterns: UPI/DR/123456/Swiggy/SBIN
        upi_parts = [p.strip() for p in re.split(r"[/|]", desc) if p.strip()]
        if len(upi_parts) >= 3 and upi_parts[0].upper().startswith("UPI"):
            candidates = [p for p in upi_parts[1:] if not p.isdigit() and p.upper() not in ("DR", "CR", "UPI", "IMPS", "NEFT", "P2M", "P2A") and len(p) >= 2]
            if candidates:
                merchant = candidates[0][:80]
        if not merchant:
            merchant = desc[:60] if desc else "UPI Counterparty"
    return merchant, ref


def _map_columns(headers: list[str]) -> dict[str, int]:
    norm = [re.sub(r"[^a-z0-9]+", " ", (h or "").lower()).strip() for h in headers]
    if any(SENSITIVE_HEADER_RE.search(h) for h in norm):
        raise ValueError("Statement contains forbidden credential columns (PIN/OTP/CVV/Password). Upload rejected for your security.")

    def find_col(patterns: tuple[str, ...]) -> int | None:
        for idx, h in enumerate(norm):
            for pat in patterns:
                if pat == h or pat in h:
                    return idx
        return None

    return {
        "date": find_col(("transaction date", "txn date", "value date", "date")),
        "description": find_col(("description", "narration", "particulars", "remarks", "details", "transaction details", "note", "notes")),
        "merchant": find_col(("merchant", "payee", "counterparty", "name", "to from", "recipient")),
        "ref": find_col(("upi ref", "utr", "reference", "ref no", "transaction id", "txn id", "rrn")),
        "debit": find_col(("debit", "withdrawal", "dr amount", "paid", "expense", "outflow")),
        "credit": find_col(("credit", "deposit", "cr amount", "received", "income", "inflow")),
        "amount": find_col(("amount", "txn amount", "value")),
        "type": find_col(("type", "dr cr", "cr dr", "transaction type", "tx type")),
        "currency": find_col(("currency", "curr")),
        "method": find_col(("payment method", "method", "mode", "channel")),
    }


def _rows_from_tabular(raw_rows: list[list[str]], source_app: str) -> list[dict]:
    # Find header row within first 10 rows
    header_idx = None
    col_map = None
    for idx, row in enumerate(raw_rows[:12]):
        joined = " ".join(str(c or "") for c in row).lower()
        if ("date" in joined) and any(k in joined for k in ("amount", "debit", "credit", "withdrawal", "deposit", "narration", "particulars", "description")):
            col_map = _map_columns([str(c or "") for c in row])
            if col_map["date"] is not None:
                header_idx = idx
                break

    if header_idx is None or col_map is None:
        raise ValueError("Could not detect statement table headers (expected Date plus Amount or Debit/Credit columns).")

    parsed_rows = []
    for raw in raw_rows[header_idx + 1 :]:
        if len(parsed_rows) >= MAX_ROWS_PER_STATEMENT:
            break
        if not any(str(c or "").strip() for c in raw):
            continue

        def cell(key: str) -> str:
            ci = col_map.get(key)
            if ci is None or ci >= len(raw):
                return ""
            return str(raw[ci] or "").strip()

        tx_date = _parse_date(cell("date"))
        if not tx_date:
            continue

        desc_raw = cell("description") or cell("merchant")
        merchant_raw = cell("merchant")
        ref_raw = cell("ref")
        type_raw = cell("type").lower()
        curr_raw = (cell("currency") or "INR").upper()
        if curr_raw not in current_app.config["SUPPORTED_CURRENCIES"]:
            curr_raw = "INR"

        debit_val = _parse_amount(cell("debit"))
        credit_val = _parse_amount(cell("credit"))
        amt_val = _parse_amount(cell("amount"))

        tx_type = None
        amount = None

        if debit_val and debit_val > 0 and not (credit_val and credit_val > 0):
            tx_type = "expense"
            amount = debit_val
        elif credit_val and credit_val > 0 and not (debit_val and debit_val > 0):
            tx_type = "income"
            amount = credit_val
        elif amt_val is not None and amt_val != 0:
            raw_amt_str = cell("amount").strip()
            if amt_val < 0 or raw_amt_str.startswith("-"):
                tx_type = "expense"
                amount = abs(amt_val)
            elif raw_amt_str.startswith("+") or any(w in type_raw for w in ("cr", "credit", "received", "deposit", "income", "refund")):
                tx_type = "income"
                amount = abs(amt_val)
            elif any(w in type_raw for w in ("dr", "debit", "paid", "sent", "expense", "withdrawal")):
                tx_type = "expense"
                amount = abs(amt_val)
            else:
                # Infer from narration keywords if Type column absent
                lower_d = desc_raw.lower()
                if any(k in lower_d for k in ("/cr/", "credited", "received from", "money received", "salary", "refund", "cashback")):
                    tx_type = "income"
                else:
                    tx_type = "expense"
                amount = abs(amt_val)

        if not amount or amount <= 0:
            continue

        merchant, ref = _extract_merchant_and_ref(desc_raw, merchant_raw, ref_raw)
        clean_desc = _neutralize_formula_and_mask(desc_raw or merchant, 220)

        method_raw = cell("method")
        if method_raw in current_app.config["PAYMENT_METHODS"]:
            payment_method = method_raw
        elif source_app == "Bank Statement":
            lower_all = f"{clean_desc} {method_raw}".lower()
            if "upi" in lower_all:
                payment_method = "UPI"
            elif "credit" in lower_all:
                payment_method = "Credit Card"
            elif "debit" in lower_all or "atm" in lower_all:
                payment_method = "Debit Card"
            elif any(k in lower_all for k in ("neft", "imps", "rtgs", "net banking")):
                payment_method = "Net Banking"
            else:
                payment_method = "Net Banking"
        else:
            payment_method = "UPI"

        parsed_rows.append(
            {
                "row_index": len(parsed_rows) + 1,
                "tx_date": tx_date,
                "tx_type": tx_type,
                "amount": round(float(amount), 2),
                "currency": curr_raw,
                "merchant": merchant,
                "description": clean_desc,
                "tx_reference": ref,
                "source_app": source_app,
                "payment_method": payment_method,
                "needs_review": False,
                "review_reason": "",
            }
        )
    return parsed_rows


def _parse_csv_bytes(file_bytes: bytes, source_app: str) -> list[dict]:
    try:
        text = file_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = file_bytes.decode("latin-1", errors="replace")
    if "\x00" in text:
        raise ValueError("Invalid binary characters detected in CSV file.")
    reader = csv.reader(io.StringIO(text))
    raw_rows = [row for row in reader]
    if not raw_rows:
        raise ValueError("Uploaded CSV file is empty.")
    return _rows_from_tabular(raw_rows, source_app)


def _safe_xml_fromstring(xml_bytes: bytes) -> ET.Element:
    if len(xml_bytes) > MAX_XLSX_XML_BYTES:
        raise ValueError("XLSX XML payload exceeds safe size limit.")
    head = xml_bytes[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in head:
        raise ValueError("Unsafe XML entity declaration rejected in XLSX file.")
    return ET.fromstring(xml_bytes)


def _col_ref_to_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def _parse_xlsx_bytes(file_bytes: bytes, source_app: str) -> list[dict]:
    if not file_bytes.startswith(b"PK\x03\x04"):
        raise ValueError("Invalid XLSX file signature.")
    try:
        zf = zipfile.ZipFile(io.BytesIO(file_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError("Corrupted XLSX archive.") from exc

    with zf:
        total_uncompressed = sum(info.file_size for info in zf.infolist())
        if total_uncompressed > 30 * 1024 * 1024:
            raise ValueError("XLSX archive exceeds safe uncompressed limit.")

        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_root = _safe_xml_fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.iter():
                if si.tag.endswith("}si") or si.tag == "si":
                    parts = [t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"]
                    shared_strings.append("".join(parts))

        sheet_names = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        if not sheet_names:
            raise ValueError("No worksheet found inside XLSX file.")

        ws_root = _safe_xml_fromstring(zf.read(sheet_names[0]))
        raw_rows: list[list[str]] = []
        for row_el in ws_root.iter():
            if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                continue
            cells_dict: dict[int, str] = {}
            max_col = 0
            for c_el in row_el:
                if not (c_el.tag.endswith("}c") or c_el.tag == "c"):
                    continue
                ref = c_el.attrib.get("r", "")
                col_idx = _col_ref_to_index(ref) if ref else len(cells_dict)
                max_col = max(max_col, col_idx)
                c_type = c_el.attrib.get("t", "")
                val = ""
                if c_type == "inlineStr":
                    val = "".join(t.text or "" for t in c_el.iter() if t.tag.endswith("}t") or t.tag == "t")
                else:
                    v_el = next((ch for ch in c_el if ch.tag.endswith("}v") or ch.tag == "v"), None)
                    if v_el is not None and v_el.text is not None:
                        if c_type == "s" and v_el.text.isdigit():
                            s_idx = int(v_el.text)
                            val = shared_strings[s_idx] if s_idx < len(shared_strings) else ""
                        else:
                            val = v_el.text
                cells_dict[col_idx] = val
            if cells_dict:
                raw_rows.append([cells_dict.get(i, "") for i in range(max_col + 1)])

    if not raw_rows:
        raise ValueError("Worksheet is empty.")
    return _rows_from_tabular(raw_rows, source_app)


MONTH_NAMES_RE = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
PDF_DATE_TOKEN_RE = re.compile(
    rf"\b(\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}[-/]\d{{1,2}}[-/]\d{{2,4}}|\d{{1,2}}[-\s]+{MONTH_NAMES_RE}[,\s'\u2018\u2019-]+\d{{2,4}}|{MONTH_NAMES_RE}\s+\d{{1,2}}[,\s]+\d{{2,4}})\b",
    re.I,
)
PDF_LINE_START_DATE_RE = re.compile(
    rf"^\s*(?:[-•*]\s*)?(\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}[-/]\d{{1,2}}[-/]\d{{2,4}}|\d{{1,2}}[-\s]+{MONTH_NAMES_RE}[,\s'\u2018\u2019-]+\d{{2,4}}|{MONTH_NAMES_RE}\s+\d{{1,2}}[,\s]+\d{{2,4}})\b",
    re.I,
)
PDF_BOILERPLATE_RE = re.compile(
    r"^(?:page\s+\d+(?:\s+of\s+\d+)?|date\s*(?:&|and)?\s*time\b|transaction\s+details\b|passbook\s+statement\b|statement\s+(?:period|for|summary)\b|opening\s+balance\b|closing\s+balance\b|total\s+money\s+(?:paid|received)\b|paytm\s+payments\s+bank\b|note:\s+this\s+is\s+a\s+system)",
    re.I,
)
PDF_CURRENCY_AMT_RE = re.compile(
    r"([+-])?\s*(?:₹|Rs\.?|INR)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*(DR|CR|Debit|Credit)?\b",
    re.I,
)
PDF_DECIMAL_AMT_RE = re.compile(
    r"([+-])?\s*([0-9][0-9,]*\.[0-9]{2})\s*(DR|CR|Debit|Credit)?\b",
    re.I,
)
PDF_BALANCE_CLAUSE_RE = re.compile(
    r"\b(?:bal(?:ance)?|closing\s+bal(?:ance)?)\s*[:\-]?\s*(?:₹|Rs\.?|INR)?\s*[+-]?\s*[0-9][0-9,]*(?:\.[0-9]{1,2})?\s*(?:CR|DR)?",
    re.I,
)


def _extract_pdf_pages(file_bytes: bytes) -> dict:
    """
    Extract structured tables and layout-preserved text per page using pdfplumber and pypdf.
    Detects encrypted PDFs, scanned/image-only PDFs, and collects per-page errors safely.
    """
    if not file_bytes.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF file signature.")

    try:
        from pypdf import PdfReader
    except ImportError:
        PdfReader = None

    try:
        import pdfplumber
    except ImportError:
        pdfplumber = None

    page_errors: list[str] = []
    has_images = False
    num_pages = 0

    if b"/Encrypt" in file_bytes:
        raise ValueError("Password-protected/encrypted PDF statements cannot be parsed automatically. Please unlock the PDF or export as CSV/XLSX.")

    if PdfReader is not None:
        try:
            reader = PdfReader(io.BytesIO(file_bytes))
            if reader.is_encrypted:
                raise ValueError("Password-protected/encrypted PDF statements cannot be parsed automatically. Please unlock the PDF or export as CSV/XLSX.")
            num_pages = len(reader.pages)
        except ValueError:
            raise
        except Exception as exc:
            if "encrypt" in str(exc).lower() or "password" in str(exc).lower():
                raise ValueError("Password-protected/encrypted PDF statements cannot be parsed automatically. Please unlock the PDF or export as CSV/XLSX.") from exc
    elif b"/Encrypt" in file_bytes:
        raise ValueError("Password-protected/encrypted PDF statements cannot be parsed automatically. Please unlock the PDF or export as CSV/XLSX.")

    page_lines: list[tuple[int, str]] = []
    table_rows: list[list[str]] = []

    if pdfplumber is not None:
        try:
            with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
                num_pages = len(pdf.pages)
                for p_idx, page in enumerate(pdf.pages[:100], start=1):
                    try:
                        if getattr(page, "images", None):
                            has_images = True
                        # 1. Extract tables if present
                        tables = page.extract_tables() or []
                        for tbl in tables:
                            for row in tbl or []:
                                cleaned_row = [re.sub(r"\s+", " ", str(c or "")).strip() for c in row]
                                if any(cleaned_row):
                                    table_rows.append(cleaned_row)

                        # 2. Extract layout-preserved text lines
                        txt = page.extract_text(layout=True) or page.extract_text() or ""
                        for ln in txt.splitlines():
                            s = ln.strip()
                            if s:
                                page_lines.append((p_idx, s))
                    except Exception as exc:
                        page_errors.append(f"Page {p_idx}: {exc}")
        except Exception as exc:
            if "password" in str(exc).lower() or "encrypt" in str(exc).lower():
                raise ValueError("Password-protected/encrypted PDF statements cannot be parsed automatically. Please unlock the PDF or export as CSV/XLSX.") from exc
            page_errors.append(f"PDF layout reader fallback triggered: {exc}")

    # Fallback / supplement with pypdf if pdfplumber extracted no lines
    if not page_lines and PdfReader is not None:
        try:
            reader = PdfReader(io.BytesIO(file_bytes))
            num_pages = len(reader.pages)
            for p_idx, page in enumerate(reader.pages[:100], start=1):
                try:
                    if getattr(page, "images", None):
                        has_images = True
                    txt = page.extract_text() or ""
                    for ln in txt.splitlines():
                        s = ln.strip()
                        if s:
                            page_lines.append((p_idx, s))
                except Exception as exc:
                    page_errors.append(f"Page {p_idx}: {exc}")
        except Exception as exc:
            page_errors.append(f"PDF text extraction error: {exc}")

    if not page_lines and not table_rows:
        if has_images or b"/Image" in file_bytes:
            raise ValueError(
                "This appears to be a scanned or image-only PDF with no extractable text layer. "
                "OCR is required to read scanned receipts/statements — use Receipt Scanner or export a text-based PDF/CSV/XLSX."
            )
        err_hint = f" ({'; '.join(page_errors[:2])})" if page_errors else ""
        raise ValueError(f"No extractable text layer found in this PDF{err_hint}. Try exporting CSV or XLSX from your UPI/bank app.")

    return {
        "page_count": num_pages,
        "page_lines": page_lines,
        "table_rows": table_rows,
        "page_errors": page_errors,
    }


def _deduplicate_repeated_table_headers(raw_rows: list[list[str]]) -> list[list[str]]:
    """Strip repeated table header rows caused by multi-page PDF page breaks."""
    cleaned: list[list[str]] = []
    header_sig: tuple[str, ...] | None = None
    for row in raw_rows:
        sig = tuple(re.sub(r"\s+", " ", str(c or "").lower()).strip() for c in row)
        if header_sig is None:
            joined = " ".join(sig)
            if "date" in joined and any(k in joined for k in ("amount", "debit", "credit", "withdrawal", "deposit", "details", "narration")):
                header_sig = sig
            cleaned.append(row)
        elif sig == header_sig:
            continue
        else:
            cleaned.append(row)
    return cleaned


def _parse_pdf_bytes(file_bytes: bytes, source_app: str) -> tuple[list[dict], list[str], int]:
    """
    Parse text-based PDF statements (including Paytm, PhonePe, GPay, and Bank statements).
    Returns (parsed_rows, extraction_warnings, page_count).
    """
    extracted = _extract_pdf_pages(file_bytes)
    warnings: list[str] = list(extracted["page_errors"])
    page_count = extracted["page_count"]

    # Path A: Structured tables extracted across pages (e.g., bordered Paytm/Bank statement tables)
    if extracted["table_rows"]:
        try:
            dedup_tbl = _deduplicate_repeated_table_headers(extracted["table_rows"])
            tbl_parsed = _rows_from_tabular(dedup_tbl, source_app)
            if tbl_parsed:
                return tbl_parsed, warnings, page_count
        except ValueError:
            pass

    # Path B: Layout-aware multiline text block parser (Paytm Passbook / UPI PDFs across page breaks)
    blocks: list[tuple[int, list[str]]] = []
    for p_num, raw_ln in extracted["page_lines"]:
        ln = re.sub(r"\s{2,}", "  ", raw_ln).strip()
        if not ln or PDF_BOILERPLATE_RE.match(ln):
            continue
        if PDF_LINE_START_DATE_RE.match(ln):
            blocks.append((p_num, [ln]))
        elif blocks:
            blocks[-1][1].append(ln)

    parsed_rows: list[dict] = []
    for p_num, block_lines in blocks:
        if len(parsed_rows) >= MAX_ROWS_PER_STATEMENT:
            break
        joined_block = " ".join(block_lines)
        dm = PDF_DATE_TOKEN_RE.search(block_lines[0])
        if not dm:
            continue
        tx_date = _parse_date(dm.group(1))
        if not tx_date:
            warnings.append(f"Page {p_num}: Skipped entry with unrecognized date '{dm.group(1)}'.")
            continue

        # Remove leading date + time and boilerplate numeric tokens before scanning amounts
        rest = (block_lines[0][:dm.start()] + " " + block_lines[0][dm.end():] + " " + " ".join(block_lines[1:])).strip()
        cleaned_for_amt = rest
        cleaned_for_amt = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM)?\b", " ", cleaned_for_amt, flags=re.I)
        cleaned_for_amt = UPI_REF_RE.sub(" ", cleaned_for_amt)
        cleaned_for_amt = STANDALONE_UTR_RE.sub(" ", cleaned_for_amt)
        cleaned_for_amt = re.sub(r"\b(?:Order\s*ID|Paytm\s*Ref|Ref\s*No|A/c|Account)\s*[:#-]?\s*[A-Z0-9-]{4,24}", " ", cleaned_for_amt, flags=re.I)
        cleaned_for_amt = re.sub(r"(?:\+91[\s-]?)?\b[6-9]\d{9}\b", " ", cleaned_for_amt)
        cleaned_for_amt = PDF_BALANCE_CLAUSE_RE.sub(" ", cleaned_for_amt)

        amt_matches = list(PDF_CURRENCY_AMT_RE.finditer(cleaned_for_amt))
        if not amt_matches:
            amt_matches = list(PDF_DECIMAL_AMT_RE.finditer(cleaned_for_amt))

        chosen_amt = None
        chosen_sign = ""
        chosen_dir = ""
        ambiguous_amt = False

        valid_cands = []
        for am in amt_matches:
            val = _parse_amount(am.group(2))
            if val and 0 < val < 10_000_000:
                valid_cands.append((val, (am.group(1) or "").strip(), (am.group(3) or "").strip().lower()))

        if not valid_cands:
            # Do NOT invent missing amounts; log warning only if block looks like a transaction
            if any(k in joined_block.lower() for k in ("paid", "received", "upi", "transfer", "sent", "debit", "credit")):
                snippet = sanitize_text(joined_block, 45)
                warnings.append(f"Page {p_num}: Skipped malformed transaction near '{snippet}' (no valid amount found).")
            continue

        # Prefer signed/labeled candidate; if multiple bare amounts (e.g. Amount + Running Balance), take the first (transaction amount)
        signed_cands = [c for c in valid_cands if c[1] in ("-", "+") or c[2] in ("dr", "cr", "debit", "credit")]
        if signed_cands:
            chosen_amt, chosen_sign, chosen_dir = signed_cands[0]
        else:
            chosen_amt, chosen_sign, chosen_dir = valid_cands[0]
            if len(valid_cands) > 1:
                ambiguous_amt = True

        lower_rec = joined_block.lower()
        explicit_direction = True
        if chosen_sign == "-" or chosen_dir in ("dr", "debit"):
            tx_type = "expense"
        elif chosen_sign == "+" or chosen_dir in ("cr", "credit"):
            tx_type = "income"
        else:
            explicit_direction = False
            if any(k in lower_rec for k in ("received from", "money received", "credited", "refund", "cashback", "/cr/", "salary", "deposit")):
                tx_type = "income"
            else:
                tx_type = "expense"

        merchant, ref = _extract_merchant_and_ref(joined_block)
        clean_desc = _neutralize_formula_and_mask(
            re.sub(r"^\s*\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM)?\s*", "", rest, flags=re.I),
            220,
        )

        review_reasons = []
        if not explicit_direction:
            review_reasons.append("Debit/Credit direction inferred from description")
        if ambiguous_amt:
            review_reasons.append("Multiple amounts on row (verify amount vs balance)")

        parsed_rows.append(
            {
                "row_index": len(parsed_rows) + 1,
                "tx_date": tx_date,
                "tx_type": tx_type,
                "amount": chosen_amt,
                "currency": "INR",
                "merchant": merchant,
                "description": clean_desc,
                "tx_reference": ref,
                "source_app": source_app,
                "payment_method": "UPI" if ("upi" in lower_rec or source_app != "Bank Statement") else "Net Banking",
                "needs_review": len(review_reasons) > 0,
                "review_reason": "; ".join(review_reasons),
            }
        )

    if not parsed_rows:
        raise ValueError(
            "Could not extract structured transaction records from this PDF statement. "
            "Verify it is a text-based UPI/bank statement PDF (not scanned) or export as CSV/XLSX."
        )
    return parsed_rows, warnings, page_count


def _detect_duplicates(user_id: int, rows: list[dict]) -> None:
    """Detect duplicates against user's existing SQLite transactions and intra-batch rows."""
    db = get_db()
    existing = db.execute(
        "SELECT id, tx_date, tx_type, amount, currency, notes, tx_reference FROM transactions WHERE user_id = ?",
        (user_id,),
    ).fetchall()

    ref_map: dict[str, int] = {}
    sig_map: dict[tuple, list[dict]] = {}

    for row in existing:
        r = dict(row)
        if r["tx_reference"] and len(r["tx_reference"]) >= 6:
            ref_map[r["tx_reference"].upper()] = r["id"]
        sig = (r["tx_date"], r["tx_type"], round(float(r["amount"]), 2), r["currency"].upper())
        sig_map.setdefault(sig, []).append(r)

    seen_batch_refs: set[str] = set()
    seen_batch_sigs: set[tuple] = set()

    for item in rows:
        ref = (item.get("tx_reference") or "").upper()
        sig = (item["tx_date"], item["tx_type"], round(float(item["amount"]), 2), item["currency"].upper())
        norm_desc = re.sub(r"[^a-z0-9]", "", (item.get("merchant") or item.get("description") or "").lower())

        is_dup = False
        dup_reason = ""
        matched_id = None

        if ref and len(ref) >= 6:
            if ref in ref_map:
                is_dup = True
                matched_id = ref_map[ref]
                dup_reason = f"Exact transaction reference '{ref}' already exists in ledger (#{matched_id})."
            elif ref in seen_batch_refs:
                is_dup = True
                dup_reason = f"Duplicate transaction reference '{ref}' repeated within this statement."
            else:
                seen_batch_refs.add(ref)

        if not is_dup and sig in sig_map:
            for cand in sig_map[sig]:
                cand_norm = re.sub(r"[^a-z0-9]", "", (cand["notes"] or "").lower())
                if not norm_desc or not cand_norm or norm_desc[:12] in cand_norm or cand_norm[:12] in norm_desc:
                    is_dup = True
                    matched_id = cand["id"]
                    dup_reason = f"Matches existing transaction #{matched_id} ({cand['tx_date']}, {cand['amount']} {cand['currency']})."
                    break

        if not is_dup:
            batch_sig = (sig[0], sig[1], sig[2], sig[3], norm_desc[:16])
            if batch_sig in seen_batch_sigs:
                is_dup = True
                dup_reason = "Identical date, amount, and merchant repeated in this file."
            else:
                seen_batch_sigs.add(batch_sig)

        item["is_duplicate"] = is_dup
        item["duplicate_reason"] = dup_reason
        item["matched_tx_id"] = matched_id
        item["decision"] = "skip" if is_dup else "import"
        if is_dup:
            item["needs_review"] = True
            item["review_reason"] = (item.get("review_reason") + "; " if item.get("review_reason") else "") + "Potential duplicate"


def create_import_preview(user_id: int, file_bytes: bytes, filename: str, source_app: str, ai_consent: bool = False) -> dict:
    """Validate, parse, run Expense Intelligence & duplicate detection, and store preview batch."""
    if source_app not in ALLOWED_SOURCE_APPS:
        raise ValueError(f"Unsupported source app: {source_app}.")

    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_FORMATS:
        raise ValueError("Unsupported file format. Please upload a CSV, XLSX, or text-based PDF statement.")
    if len(file_bytes) == 0:
        raise ValueError("Uploaded statement file is empty.")
    if len(file_bytes) > MAX_STATEMENT_BYTES:
        raise ValueError("Statement file exceeds the 5 MB security limit.")

    run_id = start_agent_run(user_id, "upi_sync", f"Analyze {source_app} statement '{filename}'", "ai_consented" if ai_consent else "rule_based")
    t0 = time.perf_counter()

    extraction_warnings: list[str] = []
    page_count = 1
    if ext == ".csv":
        rows = _parse_csv_bytes(file_bytes, source_app)
    elif ext == ".xlsx":
        rows = _parse_xlsx_bytes(file_bytes, source_app)
    else:
        rows, extraction_warnings, page_count = _parse_pdf_bytes(file_bytes, source_app)

    if not rows:
        raise ValueError("No valid debit or credit transactions found in the uploaded statement.")

    _detect_duplicates(user_id, rows)
    intel = analyze_imported_batch(rows, ai_consent=ai_consent)

    debit_count = sum(1 for r in rows if r["tx_type"] == "expense")
    credit_count = sum(1 for r in rows if r["tx_type"] == "income")
    dup_count = sum(1 for r in rows if r["is_duplicate"])
    review_count = sum(1 for r in rows if r["needs_review"])

    dur = int((time.perf_counter() - t0) * 1000)
    log_agent_step(
        run_id, user_id, 1, "Expense Intelligence Agent",
        f"Parse {source_app} ({ext.lstrip('.').upper()}) statement, categorize rows & detect duplicates",
        "upi_statement_analyze",
        {"source_app": source_app, "format": ext, "ai_consent": ai_consent},
        {
            "total_detected": len(rows),
            "debit_count": debit_count,
            "credit_count": credit_count,
            "duplicate_count": dup_count,
            "manual_review_count": review_count,
            "ai_mode": intel["ai_mode"],
        },
        "completed", dur,
    )

    analytics_payload = {
        "total_detected": len(rows),
        "debit_count": debit_count,
        "credit_count": credit_count,
        "imported_count": 0,
        "duplicate_count": dup_count,
        "manual_review_count": review_count,
        "ai_mode_label": intel["ai_mode_label"],
        "category_distribution": intel["category_distribution"],
        "frequent_merchants": intel["frequent_merchants"],
        "recurring_payments": intel["recurring_payments"],
        "unusual_spending": intel["unusual_spending"],
        "savings_opportunities": intel["savings_opportunities"],
        "extraction_warnings": extraction_warnings[:20],
        "page_count": page_count,
    }

    db = get_db()
    cur = db.execute(
        """
        INSERT INTO upi_import_batches (
            user_id, source_app, filename, file_format, status,
            total_detected, debit_count, credit_count, imported_count,
            duplicate_count, manual_review_count, ai_mode, ai_consent,
            analytics_json, audit_notes
        )
        VALUES (?, ?, ?, ?, 'preview', ?, ?, ?, 0, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            source_app,
            sanitize_text(filename, 120),
            ext.lstrip(".").upper(),
            len(rows),
            debit_count,
            credit_count,
            dup_count,
            review_count,
            intel["ai_mode"],
            1 if ai_consent else 0,
            json.dumps(analytics_payload),
            f"Parsed {len(rows)} row(s) from {source_app}. Awaiting user confirmation.",
        ),
    )
    batch_id = cur.lastrowid

    for r in rows:
        db.execute(
            """
            INSERT INTO upi_import_items (
                batch_id, user_id, row_index, tx_date, tx_type, amount, currency,
                merchant, description, tx_reference, source_app, payment_method,
                suggested_category, chosen_category, ai_explanation, ai_engine_mode,
                is_duplicate, duplicate_reason, matched_tx_id,
                needs_review, review_reason, decision
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                batch_id,
                user_id,
                r["row_index"],
                r["tx_date"],
                r["tx_type"],
                r["amount"],
                r["currency"],
                r["merchant"],
                r["description"],
                r["tx_reference"],
                r["source_app"],
                r["payment_method"],
                r["suggested_category"],
                r["chosen_category"],
                r["ai_explanation"],
                r["ai_engine_mode"],
                1 if r["is_duplicate"] else 0,
                r["duplicate_reason"],
                r["matched_tx_id"],
                1 if r["needs_review"] else 0,
                r["review_reason"],
                r["decision"],
            ),
        )
    db.commit()

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    update_run_stage(
        run_id, user_id, "User approval",
        [
            {"stage": "Request received", "status": "completed", "detail": f"Uploaded {source_app} statement", "timestamp": now_iso},
            {"stage": "Agent execution", "status": "completed", "detail": f"Categorized {len(rows)} transactions ({dup_count} suspected duplicates)", "timestamp": now_iso},
            {"stage": "User approval", "status": "pending", "detail": "Preview staged — waiting for user confirmation before saving.", "timestamp": now_iso},
        ],
        status="awaiting_approval",
        summary=f"Staged {len(rows)} transactions from {source_app} ({dup_count} suspected duplicates). Review and confirm to import.",
    )

    return get_batch_detail(user_id, batch_id)


def get_batch_detail(user_id: int, batch_id: int) -> dict | None:
    db = get_db()
    b_row = db.execute("SELECT * FROM upi_import_batches WHERE id = ? AND user_id = ?", (batch_id, user_id)).fetchone()
    if not b_row:
        return None
    batch = dict(b_row)
    batch["analytics"] = json.loads(batch.pop("analytics_json") or "{}")
    item_rows = db.execute(
        "SELECT * FROM upi_import_items WHERE batch_id = ? AND user_id = ? ORDER BY row_index ASC",
        (batch_id, user_id),
    ).fetchall()
    batch["items"] = [dict(r) for r in item_rows]
    return batch


def list_import_batches(user_id: int, limit: int = 15) -> list[dict]:
    db = get_db()
    rows = db.execute(
        "SELECT * FROM upi_import_batches WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["analytics"] = json.loads(d.pop("analytics_json") or "{}")
        out.append(d)
    return out


def confirm_import_batch(user_id: int, batch_id: int, decisions: list[dict] | None = None) -> dict:
    """Confirm and write user-approved statement rows into the transactions ledger atomically."""
    db = get_db()
    batch = db.execute("SELECT * FROM upi_import_batches WHERE id = ? AND user_id = ?", (batch_id, user_id)).fetchone()
    if not batch:
        raise LookupError("Import batch not found.")
    if batch["status"] != "preview":
        raise ValueError(f"Import batch is already '{batch['status']}'.")

    items = db.execute(
        "SELECT * FROM upi_import_items WHERE batch_id = ? AND user_id = ? ORDER BY row_index ASC",
        (batch_id, user_id),
    ).fetchall()
    decisions_map = {int(d["id"]): d for d in (decisions or []) if isinstance(d, dict) and d.get("id") is not None}

    exp_cats = set(current_app.config["EXPENSE_CATEGORIES"])
    inc_cats = set(current_app.config["INCOME_CATEGORIES"])
    pay_methods = set(current_app.config["PAYMENT_METHODS"])

    imported_count = 0
    skipped_count = 0
    cat_totals: Counter = Counter()
    imported_debits = 0
    imported_credits = 0

    for item in items:
        upd = decisions_map.get(item["id"], {})
        dec = (upd.get("decision") or item["decision"] or "import").strip().lower()
        if dec not in ("import", "skip"):
            dec = "skip"

        tx_type = (upd.get("tx_type") or item["tx_type"]).strip().lower()
        if tx_type not in ("expense", "income"):
            tx_type = item["tx_type"]

        chosen_cat = sanitize_text(upd.get("chosen_category") or item["chosen_category"], 40)
        allowed = exp_cats if tx_type == "expense" else inc_cats
        if chosen_cat not in allowed:
            chosen_cat = "Other"

        payment_method = sanitize_text(upd.get("payment_method") or item["payment_method"], 40)
        if payment_method not in pay_methods:
            payment_method = "UPI"

        tx_date = sanitize_text(upd.get("tx_date") or item["tx_date"], 20)
        if not validate_iso_date(tx_date):
            tx_date = item["tx_date"]

        try:
            tx_amount = round(float(upd.get("amount") if upd.get("amount") is not None else item["amount"]), 2)
        except (TypeError, ValueError):
            tx_amount = round(float(item["amount"]), 2)

        notes = sanitize_text(upd.get("notes") or f"{item['merchant']} — {item['description']}"[:240], 240)

        if dec == "skip":
            db.execute(
                "UPDATE upi_import_items SET decision = 'skip', tx_type = ?, chosen_category = ? WHERE id = ? AND user_id = ?",
                (tx_type, chosen_cat, item["id"], user_id),
            )
            skipped_count += 1
            continue

        if not validate_iso_date(tx_date) or tx_amount <= 0:
            db.execute(
                "UPDATE upi_import_items SET decision = 'skip', review_reason = 'Invalid date or amount' WHERE id = ? AND user_id = ?",
                (item["id"], user_id),
            )
            skipped_count += 1
            continue

        cur = db.execute(
            """
            INSERT INTO transactions (
                user_id, tx_type, amount, currency, category, payment_method,
                tx_date, notes, tx_reference, source_app, import_batch_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                tx_type,
                tx_amount,
                item["currency"],
                chosen_cat,
                payment_method,
                tx_date,
                notes,
                item["tx_reference"],
                item["source_app"],
                batch_id,
            ),
        )
        saved_id = cur.lastrowid
        db.execute(
            """
            UPDATE upi_import_items
            SET decision = 'imported', tx_date = ?, amount = ?, tx_type = ?, chosen_category = ?, payment_method = ?, saved_tx_id = ?
            WHERE id = ? AND user_id = ?
            """,
            (tx_date, tx_amount, tx_type, chosen_cat, payment_method, saved_id, item["id"], user_id),
        )
        imported_count += 1
        if tx_type == "expense":
            imported_debits += 1
            cat_totals[chosen_cat] += tx_amount
        else:
            imported_credits += 1

    analytics = json.loads(batch["analytics_json"] or "{}")
    analytics["imported_count"] = imported_count
    analytics["skipped_count"] = skipped_count
    analytics["imported_debits"] = imported_debits
    analytics["imported_credits"] = imported_credits
    if cat_totals:
        analytics["category_distribution"] = [
            {"category": k, "amount": round(v, 2)}
            for k, v in sorted(cat_totals.items(), key=lambda kv: kv[1], reverse=True)
        ]

    db.execute(
        """
        UPDATE upi_import_batches
        SET status = 'confirmed',
            imported_count = ?,
            analytics_json = ?,
            audit_notes = ?,
            confirmed_at = datetime('now')
        WHERE id = ? AND user_id = ?
        """,
        (
            imported_count,
            json.dumps(analytics),
            f"User confirmed {imported_count} imported transaction(s); skipped {skipped_count}.",
            batch_id,
            user_id,
        ),
    )
    db.commit()

    save_memory(
        user_id,
        "last_upi_sync",
        {
            "batch_id": batch_id,
            "source_app": batch["source_app"],
            "imported_count": imported_count,
            "skipped_count": skipped_count,
            "confirmed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
    )

    return get_batch_detail(user_id, batch_id)


def cancel_import_batch(user_id: int, batch_id: int) -> dict:
    db = get_db()
    batch = db.execute("SELECT * FROM upi_import_batches WHERE id = ? AND user_id = ?", (batch_id, user_id)).fetchone()
    if not batch:
        raise LookupError("Import batch not found.")
    if batch["status"] != "preview":
        raise ValueError(f"Import batch is already '{batch['status']}'.")
    db.execute(
        "UPDATE upi_import_batches SET status = 'cancelled', audit_notes = 'Cancelled by user prior to import.', confirmed_at = datetime('now') WHERE id = ? AND user_id = ?",
        (batch_id, user_id),
    )
    db.execute("UPDATE upi_import_items SET decision = 'skip' WHERE batch_id = ? AND user_id = ?", (batch_id, user_id))
    db.commit()
    return get_batch_detail(user_id, batch_id)
