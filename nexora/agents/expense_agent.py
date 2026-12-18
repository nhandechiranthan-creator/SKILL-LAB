from collections import Counter, defaultdict
from datetime import datetime
import json
import os
import re
import statistics
import requests
from flask import current_app, session

from nexora.agents.agent_audit import log_agent_step
from nexora.agents.agent_tools import execute_tool

AGENT_NAME = "Expense Intelligence Agent"

KEYWORD_CATEGORY_RULES = [
    (("swiggy", "zomato", "coffee", "cafe", "restaurant", "biryani", "grocery", "groceries", "tea", "chai", "pizza", "burger", "dining", "lunch", "dinner", "blinkit", "zepto", "instamart", "bigbasket", "starbucks", "mcdonald", "dominos"), "Food"),
    (("uber", "ola", "rapido", "metro", "petrol", "fuel", "diesel", "bus", "auto", "commute", "parking", "cab", "fastag", "hpcl", "bpcl", "indian oil"), "Transportation"),
    (("flight", "indigo", "hotel", "airbnb", "irctc", "train", "resort", "trip", "goa", "ladakh", "coorg", "makemytrip", "goibibo", "yatra"), "Travel"),
    (("netflix", "spotify", "prime", "hotstar", "youtube", "icloud", "chatgpt", "claude", "subscription", "saas", "apple.com/bill", "google one"), "Subscriptions"),
    (("amazon", "flipkart", "myntra", "ajio", "meesho", "nykaa", "headphones", "shoes", "apparel", "electronics", "mall", "croma", "reliance digital"), "Shopping"),
    (("tuition", "college", "course", "udemy", "coursera", "book", "books", "exam", "skill lab", "fee", "university", "byju", "unacademy"), "Education"),
    (("pharmacy", "apollo", "hospital", "clinic", "doctor", "medicine", "health", "wellness", "dental", "1mg", "pharmeasy", "medplus"), "Healthcare"),
    (("rent", "landlord", "pg", "hostel", "maintenance", "nobroker", "society"), "Rent"),
    (("electricity", "wifi", "fiber", "broadband", "jio", "airtel", "vi ", "bsnl", "water", "gas", "bill", "recharge", "bescom", "tata power", "adani"), "Bills"),
    (("imax", "movie", "pvr", "inox", "bookmyshow", "bowling", "concert", "gaming", "playstation", "steam"), "Entertainment"),
]

INCOME_KEYWORD_RULES = [
    (("salary", "payroll", "stipend", "wages", "ctc"), "Salary"),
    (("freelance", "consulting", "consult", "upwork", "fiverr", "client", "invoice"), "Freelance"),
    (("dividend", "interest", "mutual fund", "zerodha", "groww", "sip redemption", "fd maturity", "kuvera"), "Investments"),
    (("refund", "cashback", "reversal", "reward", "return"), "Refund"),
    (("allowance", "pocket money", "father", "mother", "family"), "Allowance"),
    (("business", "merchant settlement", "store", "shop"), "Business"),
]


def infer_category_from_text(text: str, tx_type: str = "expense") -> tuple[str, str]:
    lower = (text or "").lower()
    rules = INCOME_KEYWORD_RULES if tx_type == "income" else KEYWORD_CATEGORY_RULES
    for keywords, category in rules:
        for kw in keywords:
            if kw in lower:
                return category, f"Matched '{kw}' in transaction text -> {category}."
    if tx_type == "income":
        return "Other", "No specific income source keyword matched; categorized as Other (review recommended)."
    return "Other", "No specific merchant keyword matched; categorized as Other (review recommended)."


def _optional_llm_batch_categorize(rows: list[dict]) -> tuple[dict[int, dict], str | None]:
    """Only called when user explicitly consents AND an LLM API key is configured. Sends anonymized text + amount only."""
    gemini_key = (session.get("custom_gemini_key") or current_app.config.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY") or "").strip()
    openai_key = (session.get("custom_openai_key") or current_app.config.get("OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()
    if not gemini_key and not openai_key:
        return {}, None

    ambiguous = [
        {"idx": r["row_index"], "type": r["tx_type"], "amount": r["amount"], "desc": f"{r['merchant']} {r['description']}"[:90]}
        for r in rows
        if r.get("suggested_category") == "Other"
    ][:25]
    if not ambiguous:
        return {}, None

    exp_cats = current_app.config["EXPENSE_CATEGORIES"]
    inc_cats = current_app.config["INCOME_CATEGORIES"]
    prompt = (
        "Categorize these anonymized Indian UPI/bank transactions into strictly the allowed categories.\n"
        f"Expense categories: {exp_cats}\nIncome categories: {inc_cats}\n"
        f"Rows: {json.dumps(ambiguous)}\n"
        "Return JSON array ONLY: [{\"idx\": <int>, \"category\": \"...\", \"reason\": \"short explanation\"}]"
    )

    try:
        raw_txt = ""
        used_label = None
        if gemini_key:
            model = current_app.config.get("NEXORA_AI_MODEL") or "gemini-2.5-flash"
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}",
                json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.1}},
                timeout=10,
            )
            resp.raise_for_status()
            cands = resp.json().get("candidates") or []
            if cands:
                raw_txt = cands[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                used_label = f"ai_gemini ({model})"
        elif openai_key:
            resp = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"},
                json={"model": "gpt-4o-mini", "temperature": 0.1, "messages": [{"role": "user", "content": prompt}]},
                timeout=10,
            )
            resp.raise_for_status()
            choices = resp.json().get("choices") or []
            if choices:
                raw_txt = choices[0]["message"]["content"]
                used_label = "ai_openai (gpt-4o-mini)"

        m = re.search(r"\[.*\]", raw_txt, re.S)
        if not m:
            return {}, None
        parsed = json.loads(m.group(0))
        allowed_all = set(exp_cats) | set(inc_cats)
        out = {}
        for item in parsed:
            cat = item.get("category")
            if isinstance(item.get("idx"), int) and cat in allowed_all:
                out[item["idx"]] = {
                    "category": cat,
                    "reason": str(item.get("reason") or "AI classification from anonymized merchant text.")[:180],
                }
        return out, used_label
    except Exception:
        return {}, None


def analyze_imported_batch(rows: list[dict], ai_consent: bool = False) -> dict:
    """
    Run Expense Intelligence Agent analysis strictly on actual parsed statement rows:
    - Categorization + explanations (Rule-based, optionally AI-enhanced with explicit consent)
    - Recurring payment / repeated small purchase detection
    - Frequent merchants
    - Unusual spending detection
    - Actionable savings opportunities
    """
    for r in rows:
        combined = f"{r.get('merchant', '')} {r.get('description', '')}".strip()
        cat, reason = infer_category_from_text(combined, tx_type=r["tx_type"])
        r["suggested_category"] = cat
        r["chosen_category"] = cat
        r["ai_explanation"] = reason
        r["ai_engine_mode"] = "rule_based"
        if cat == "Other":
            r["needs_review"] = True
            r["review_reason"] = (r.get("review_reason") + "; " if r.get("review_reason") else "") + "Uncategorized merchant — verify category"

    overall_ai_mode = "rule_based"
    if ai_consent:
        llm_map, used_label = _optional_llm_batch_categorize(rows)
        if llm_map and used_label:
            overall_ai_mode = used_label
            for r in rows:
                upd = llm_map.get(r["row_index"])
                if upd:
                    r["suggested_category"] = upd["category"]
                    r["chosen_category"] = upd["category"]
                    r["ai_explanation"] = upd["reason"]
                    r["ai_engine_mode"] = used_label

    debits = [r for r in rows if r["tx_type"] == "expense"]
    merchant_counts = Counter()
    merchant_totals = defaultdict(float)
    cat_totals = defaultdict(float)

    for r in debits:
        merch = (r.get("merchant") or r.get("description") or "Unknown").strip()
        merchant_counts[merch] += 1
        merchant_totals[merch] += r["amount"]
        cat_totals[r["chosen_category"]] += r["amount"]

    frequent_merchants = [
        {"merchant": m, "count": cnt, "total_amount": round(merchant_totals[m], 2)}
        for m, cnt in merchant_counts.most_common(5)
        if cnt >= 2 or len(merchant_counts) <= 5
    ]

    recurring_payments = []
    for m, cnt in merchant_counts.items():
        if cnt >= 2:
            m_rows = [r for r in debits if (r.get("merchant") or r.get("description") or "Unknown").strip() == m]
            recurring_payments.append(
                {
                    "merchant": m,
                    "occurrences": cnt,
                    "total_amount": round(sum(x["amount"] for x in m_rows), 2),
                    "category": m_rows[0]["chosen_category"],
                }
            )

    unusual_spending = []
    if len(debits) >= 4:
        amts = [r["amount"] for r in debits]
        mean_v = statistics.mean(amts)
        std_v = statistics.pstdev(amts)
        cutoff = mean_v + max(1.4 * std_v, statistics.median(amts) * 1.2)
        for r in debits:
            if r["amount"] > cutoff:
                unusual_spending.append(
                    {
                        "row_index": r["row_index"],
                        "date": r["tx_date"],
                        "merchant": r["merchant"] or r["description"],
                        "amount": r["amount"],
                        "cutoff": round(cutoff, 2),
                    }
                )

    savings_opportunities = []
    if recurring_payments:
        top_rec = max(recurring_payments, key=lambda x: x["total_amount"])
        savings_opportunities.append(
            f"Repeated spend at '{top_rec['merchant']}' ({top_rec['occurrences']}x, ₹{top_rec['total_amount']:,.2f}). Trimming 30% saves ~₹{round(top_rec['total_amount'] * 0.3, 2):,.2f}."
        )
    if cat_totals:
        top_cat, top_amt = max(cat_totals.items(), key=lambda kv: kv[1])
        savings_opportunities.append(
            f"Highest statement spend category is {top_cat} (₹{top_amt:,.2f}). Setting a cap 15% lower preserves ₹{round(top_amt * 0.15, 2):,.2f}."
        )

    return {
        "ai_mode": overall_ai_mode,
        "ai_mode_label": (
            f"AI Enhanced ({overall_ai_mode}) — With User Consent"
            if overall_ai_mode != "rule_based"
            else "Rule-Based Intelligence (Transparent Deterministic Categorization)"
        ),
        "frequent_merchants": frequent_merchants,
        "recurring_payments": recurring_payments,
        "unusual_spending": unusual_spending[:5],
        "savings_opportunities": savings_opportunities,
        "category_distribution": [
            {"category": k, "amount": round(v, 2)}
            for k, v in sorted(cat_totals.items(), key=lambda kv: kv[1], reverse=True)
        ],
    }


def run_expense_agent(user_id: int, run_id: int, step_start: int = 1, create_proposals: bool = True) -> dict:
    """Analyze transactions for miscategorizations, possible duplicates, and unusual amounts."""
    step = step_start
    tx_res = execute_tool(AGENT_NAME, "fetch_transactions", user_id, {"limit": 200}, run_id=run_id)
    txs = tx_res["output"]["transactions"]
    currency = tx_res["output"]["reporting_currency"]
    expenses = [t for t in txs if t["tx_type"] == "expense"]

    log_agent_step(
        run_id, user_id, step, AGENT_NAME,
        "Inspect recorded transactions for categorization, duplicates, and anomalies",
        "fetch_transactions", {"limit": 200},
        {"total_fetched": len(txs), "expenses_count": len(expenses), "currency": currency},
        "completed", tx_res["duration_ms"],
    )
    step += 1

    suggestions = []
    duplicates = []
    unusual = []
    proposals = []

    # 1. Category suggestions for 'Other' or mismatched notes
    for tx in expenses[:80]:
        note = tx.get("notes") or ""
        if not note.strip():
            continue
        suggested_cat, reason = infer_category_from_text(note)
        if suggested_cat != "Other" and tx["category"] != suggested_cat:
            suggestions.append(
                {
                    "transaction_id": tx["id"],
                    "tx_date": tx["tx_date"],
                    "notes": note,
                    "current_category": tx["category"],
                    "suggested_category": suggested_cat,
                    "reason": reason,
                    "amount": tx["converted_amount"],
                }
            )

    # 2. Possible duplicates (same amount + category + date within 1 day + same/empty note)
    by_sig = defaultdict(list)
    for tx in expenses:
        sig = (round(tx["original_amount"], 2), tx["original_currency"], tx["category"], (tx["notes"] or "").strip().lower())
        by_sig[sig].append(tx)

    for sig, grp in by_sig.items():
        if len(grp) >= 2:
            grp_sorted = sorted(grp, key=lambda x: x["tx_date"])
            for i in range(len(grp_sorted) - 1):
                a, b = grp_sorted[i], grp_sorted[i + 1]
                try:
                    d1 = datetime.strptime(a["tx_date"], "%Y-%m-%d").date()
                    d2 = datetime.strptime(b["tx_date"], "%Y-%m-%d").date()
                    if abs((d2 - d1).days) <= 1 and (a["notes"] or "").strip() != "":
                        duplicates.append(
                            {
                                "tx_a_id": a["id"],
                                "tx_b_id": b["id"],
                                "date_a": a["tx_date"],
                                "date_b": b["tx_date"],
                                "amount": b["converted_amount"],
                                "notes": b["notes"],
                            }
                        )
                except ValueError:
                    continue

    # 3. Unusual spending outliers
    amounts = [t["converted_amount"] for t in expenses]
    if len(amounts) >= 5:
        mean_val = statistics.mean(amounts)
        std_val = statistics.pstdev(amounts)
        cutoff = mean_val + max(1.5 * std_val, statistics.median(amounts) * 1.3)
        for tx in expenses:
            if tx["converted_amount"] > cutoff:
                unusual.append(
                    {
                        "transaction_id": tx["id"],
                        "date": tx["tx_date"],
                        "category": tx["category"],
                        "notes": tx["notes"],
                        "amount": tx["converted_amount"],
                        "baseline_cutoff": round(cutoff, 2),
                    }
                )

    if create_proposals:
        for sug in suggestions[:3]:
            prop_res = execute_tool(
                AGENT_NAME,
                "create_proposal",
                user_id,
                {
                    "action_type": "update_transaction_category",
                    "title": f"Reclassify '{sug['notes']}' -> {sug['suggested_category']}",
                    "rationale": f"{sug['reason']} Current category is '{sug['current_category']}'.",
                    "payload": {
                        "transaction_id": sug["transaction_id"],
                        "current_category": sug["current_category"],
                        "suggested_category": sug["suggested_category"],
                    },
                },
                run_id=run_id,
            )
            proposals.append(prop_res["output"])
            log_agent_step(
                run_id, user_id, step, AGENT_NAME,
                f"Propose category update for transaction #{sug['transaction_id']}",
                "create_proposal", {"transaction_id": sug["transaction_id"], "to": sug["suggested_category"]},
                prop_res["output"], "completed", prop_res["duration_ms"],
            )
            step += 1

        for dup in duplicates[:1]:
            prop_res = execute_tool(
                AGENT_NAME,
                "create_proposal",
                user_id,
                {
                    "action_type": "flag_duplicate_review",
                    "title": f"Verify possible duplicate: '{dup['notes']}' ({dup['amount']} {currency})",
                    "rationale": f"Transactions #{dup['tx_a_id']} ({dup['date_a']}) and #{dup['tx_b_id']} ({dup['date_b']}) have identical amount and note within 1 day.",
                    "payload": {"transaction_id": dup["tx_b_id"], "paired_with": dup["tx_a_id"]},
                },
                run_id=run_id,
            )
            proposals.append(prop_res["output"])
            step += 1

    return {
        "agent": AGENT_NAME,
        "next_step": step,
        "reporting_currency": currency,
        "category_suggestions": suggestions,
        "possible_duplicates": duplicates,
        "unusual_transactions": unusual[:5],
        "proposals": proposals,
    }
