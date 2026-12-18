from collections import defaultdict
from datetime import datetime, timezone

from nexora.db import get_db
from nexora.services.currency_service import convert_amount, get_exchange_rates, get_user_currency


def fetch_converted_transactions(user_id: int, target_currency: str | None = None, rates_bundle: dict | None = None) -> tuple[list[dict], str, dict]:
    """Fetch all user transactions sorted newest-first with converted amounts in target_currency."""
    db = get_db()
    reporting_currency = (target_currency or get_user_currency(user_id)).upper()
    rates_info = rates_bundle or get_exchange_rates(force_refresh=False)
    usd_rates = rates_info["rates"]

    rows = db.execute(
        """
        SELECT id, user_id, tx_type, amount, currency, category, payment_method, tx_date, notes, tx_reference, source_app, is_demo, created_at, updated_at
        FROM transactions
        WHERE user_id = ?
        ORDER BY tx_date DESC, id DESC
        """,
        (user_id,),
    ).fetchall()

    enriched = []
    for row in rows:
        item = dict(row)
        orig_curr = (item["currency"] or "INR").upper()
        conv_amt = convert_amount(item["amount"], orig_curr, reporting_currency, usd_rates)
        item["original_amount"] = round(float(item["amount"]), 2)
        item["original_currency"] = orig_curr
        item["converted_amount"] = conv_amt
        item["reporting_currency"] = reporting_currency
        enriched.append(item)

    return enriched, reporting_currency, rates_info


def get_budget_overview(user_id: int, month_key: str, reporting_currency: str, usd_rates: dict, transactions: list[dict]) -> dict:
    db = get_db()
    budget_rows = db.execute(
        """
        SELECT id, category, month_key, limit_amount, currency
        FROM budgets
        WHERE user_id = ? AND month_key = ?
        ORDER BY CASE WHEN category = 'Overall' THEN 0 ELSE 1 END, category ASC
        """,
        (user_id, month_key),
    ).fetchall()

    month_category_spend = defaultdict(float)
    total_month_spend = 0.0
    for tx in transactions:
        if tx["tx_type"] == "expense" and tx["tx_date"].startswith(month_key):
            month_category_spend[tx["category"]] += tx["converted_amount"]
            total_month_spend += tx["converted_amount"]

    items = []
    overall_budget = 0.0
    category_sum = 0.0

    for row in budget_rows:
        b = dict(row)
        limit_conv = convert_amount(b["limit_amount"], b["currency"], reporting_currency, usd_rates)
        spent = total_month_spend if b["category"] == "Overall" else month_category_spend.get(b["category"], 0.0)
        pct = round((spent / limit_conv * 100.0), 1) if limit_conv > 0 else 0.0
        status = "exceeded" if pct >= 100 else ("warning" if pct >= 75 else "safe")

        if b["category"] == "Overall":
            overall_budget = limit_conv
        else:
            category_sum += limit_conv

        items.append(
            {
                "id": b["id"],
                "category": b["category"],
                "month_key": b["month_key"],
                "original_limit": round(float(b["limit_amount"]), 2),
                "original_currency": b["currency"],
                "limit_amount": limit_conv,
                "spent_amount": round(spent, 2),
                "remaining_amount": round(limit_conv - spent, 2),
                "usage_percent": pct,
                "status": status,
                "reporting_currency": reporting_currency,
            }
        )

    effective_total_budget = overall_budget if overall_budget > 0 else category_sum
    usage_pct = round((total_month_spend / effective_total_budget * 100.0), 1) if effective_total_budget > 0 else 0.0

    alerts = [
        {
            "category": item["category"],
            "status": item["status"],
            "usage_percent": item["usage_percent"],
            "spent_amount": item["spent_amount"],
            "limit_amount": item["limit_amount"],
            "message": (
                f"{item['category']} budget exceeded ({item['usage_percent']}%)"
                if item["status"] == "exceeded"
                else f"{item['category']} budget approaching limit ({item['usage_percent']}%)"
            ),
        }
        for item in items
        if item["status"] in ("warning", "exceeded")
    ]

    return {
        "month_key": month_key,
        "total_budget": round(effective_total_budget, 2),
        "total_spent": round(total_month_spend, 2),
        "usage_percent": usage_pct,
        "budgets": items,
        "alerts": alerts,
    }


def build_dashboard_summary(user_id: int, month_key: str | None = None) -> dict:
    now = datetime.now(timezone.utc)
    active_month = month_key or now.strftime("%Y-%m")
    transactions, reporting_currency, rates_info = fetch_converted_transactions(user_id)
    usd_rates = rates_info["rates"]

    total_income = 0.0
    total_expenses = 0.0
    month_income = 0.0
    month_expenses = 0.0

    category_totals = defaultdict(float)
    month_category_totals = defaultdict(float)
    payment_totals = defaultdict(float)
    monthly_series = defaultdict(lambda: {"income": 0.0, "expense": 0.0})

    for tx in transactions:
        amt = tx["converted_amount"]
        m_key = tx["tx_date"][:7]
        if tx["tx_type"] == "income":
            total_income += amt
            monthly_series[m_key]["income"] += amt
            if m_key == active_month:
                month_income += amt
        else:
            total_expenses += amt
            monthly_series[m_key]["expense"] += amt
            category_totals[tx["category"]] += amt
            payment_totals[tx["payment_method"]] += amt
            if m_key == active_month:
                month_expenses += amt
                month_category_totals[tx["category"]] += amt

    current_balance = round(total_income - total_expenses, 2)
    monthly_savings = round(month_income - month_expenses, 2)
    savings_rate = round((monthly_savings / month_income * 100.0), 1) if month_income > 0 else 0.0

    # Sort last 12 months chronologically
    sorted_months = sorted(monthly_series.keys())[-12:]
    trends = [
        {
            "month": m,
            "income": round(monthly_series[m]["income"], 2),
            "expense": round(monthly_series[m]["expense"], 2),
            "savings": round(monthly_series[m]["income"] - monthly_series[m]["expense"], 2),
        }
        for m in sorted_months
    ]

    expense_breakdown = [
        {"category": cat, "amount": round(val, 2)}
        for cat, val in sorted(category_totals.items(), key=lambda kv: kv[1], reverse=True)
    ]

    month_expense_breakdown = [
        {"category": cat, "amount": round(val, 2)}
        for cat, val in sorted(month_category_totals.items(), key=lambda kv: kv[1], reverse=True)
    ]

    payment_breakdown = [
        {"method": method, "amount": round(val, 2)}
        for method, val in sorted(payment_totals.items(), key=lambda kv: kv[1], reverse=True)
    ]

    budgets = get_budget_overview(user_id, active_month, reporting_currency, usd_rates, transactions)

    # Goals summary
    db = get_db()
    goal_rows = db.execute(
        "SELECT id, title, goal_type, target_amount, current_amount, monthly_contribution, currency FROM goals WHERE user_id = ? ORDER BY id DESC",
        (user_id,),
    ).fetchall()

    goals_summary = []
    total_goal_target = 0.0
    total_goal_saved = 0.0
    for g_row in goal_rows:
        g_item = dict(g_row)
        target_conv = convert_amount(g_item["target_amount"], g_item["currency"], reporting_currency, usd_rates)
        curr_conv = convert_amount(g_item["current_amount"], g_item["currency"], reporting_currency, usd_rates)
        monthly_conv = convert_amount(g_item["monthly_contribution"], g_item["currency"], reporting_currency, usd_rates)
        pct = min(100.0, round((curr_conv / target_conv * 100.0), 1)) if target_conv > 0 else 0.0
        total_goal_target += target_conv
        total_goal_saved += curr_conv
        goals_summary.append(
            {
                "id": g_item["id"],
                "title": g_item["title"],
                "goal_type": g_item["goal_type"],
                "target_amount": target_conv,
                "current_amount": curr_conv,
                "monthly_contribution": monthly_conv,
                "progress_percent": pct,
                "reporting_currency": reporting_currency,
            }
        )

    overall_goal_progress = round((total_goal_saved / total_goal_target * 100.0), 1) if total_goal_target > 0 else 0.0

    return {
        "reporting_currency": reporting_currency,
        "active_month": active_month,
        "rate_info": {
            "is_live": rates_info["is_live"],
            "rate_status": rates_info["rate_status"],
            "status_label": rates_info["status_label"],
            "fetched_at": rates_info["fetched_at"],
        },
        "kpis": {
            "total_income": round(total_income, 2),
            "total_expenses": round(total_expenses, 2),
            "current_balance": current_balance,
            "month_income": round(month_income, 2),
            "month_expenses": round(month_expenses, 2),
            "monthly_savings": monthly_savings,
            "savings_rate": savings_rate,
            "budget_total": budgets["total_budget"],
            "budget_spent": budgets["total_spent"],
            "budget_usage_percent": budgets["usage_percent"],
            "goals_saved": round(total_goal_saved, 2),
            "goals_target": round(total_goal_target, 2),
            "goals_progress_percent": overall_goal_progress,
            "transaction_count": len(transactions),
        },
        "recent_transactions": transactions[:10],
        "expense_breakdown": expense_breakdown,
        "month_expense_breakdown": month_expense_breakdown,
        "payment_breakdown": payment_breakdown,
        "monthly_trends": trends,
        "budgets": budgets,
        "goals": goals_summary,
    }
