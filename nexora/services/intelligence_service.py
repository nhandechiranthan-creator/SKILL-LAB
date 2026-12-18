from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import json
import math
import statistics

from nexora.db import get_db
from nexora.services.analytics_service import build_dashboard_summary, fetch_converted_transactions
from nexora.services.currency_service import convert_amount


def simulate_future_wallet(user_id: int, params: dict) -> dict:
    summary = build_dashboard_summary(user_id)
    currency = summary["reporting_currency"]
    kpis = summary["kpis"]

    daily_saving = max(0.0, float(params.get("daily_saving", 100.0)))
    baseline_monthly_savings = float(
        params.get("current_monthly_savings")
        if params.get("current_monthly_savings") is not None
        else max(0.0, kpis["monthly_savings"])
    )
    spending_cut_pct = max(0.0, min(80.0, float(params.get("spending_cut_pct", 0.0))))
    annual_yield_pct = max(0.0, min(20.0, float(params.get("annual_yield_pct", 0.0))))
    monthly_expenses_ref = max(0.0, float(kpis["month_expenses"]))
    monthly_cut_gain = round(monthly_expenses_ref * (spending_cut_pct / 100.0), 2)

    goal_id = params.get("goal_id")
    selected_goal = None
    if goal_id:
        for g in summary["goals"]:
            if str(g["id"]) == str(goal_id):
                selected_goal = g
                break

    goal_target = float(
        params.get("goal_target")
        if params.get("goal_target") is not None
        else (selected_goal["target_amount"] if selected_goal else 50000.0)
    )
    goal_current = float(
        params.get("goal_current")
        if params.get("goal_current") is not None
        else (selected_goal["current_amount"] if selected_goal else 0.0)
    )
    goal_title = selected_goal["title"] if selected_goal else (params.get("goal_title") or "Custom Target Goal")
    remaining_goal_need = max(0.0, goal_target - goal_current)

    # Daily rates
    current_daily_rate = max(0.0, baseline_monthly_savings / 30.0)
    simulated_daily_rate = current_daily_rate + daily_saving + (monthly_cut_gain / 30.0)
    daily_yield_rate = (annual_yield_pct / 100.0) / 365.0

    def project_series(rate_per_day: float, apply_yield: bool) -> dict[int, float]:
        out = {}
        acc = 0.0
        for day in range(1, 366):
            acc += rate_per_day
            if apply_yield and daily_yield_rate > 0:
                acc *= (1.0 + daily_yield_rate)
            if day in (30, 90, 180, 365):
                out[day] = round(acc, 2)
        return out

    current_proj = project_series(current_daily_rate, False)
    sim_proj = project_series(simulated_daily_rate, annual_yield_pct > 0)

    # Timeline checkpoints for smooth Chart.js visualization
    checkpoints = [0, 30, 60, 90, 120, 150, 180, 210, 240, 270, 300, 330, 365]
    timeline = []
    acc_curr = goal_current
    acc_sim = goal_current
    for day in range(0, 366):
        if day > 0:
            acc_curr += current_daily_rate
            acc_sim += simulated_daily_rate
            if daily_yield_rate > 0:
                acc_sim *= (1.0 + daily_yield_rate)
        if day in checkpoints:
            timeline.append(
                {
                    "day": day,
                    "label": f"Day {day}",
                    "current_pace": round(acc_curr, 2),
                    "simulated_pace": round(acc_sim, 2),
                    "extra_saved": round(acc_sim - acc_curr, 2),
                }
            )

    def estimate_days(rate_per_day: float) -> int | None:
        if remaining_goal_need <= 0:
            return 0
        if rate_per_day <= 0:
            return None
        return int(math.ceil(remaining_goal_need / rate_per_day))

    curr_days = estimate_days(current_daily_rate)
    sim_days = estimate_days(simulated_daily_rate)
    now_date = datetime.now(timezone.utc).date()

    def date_str(days: int | None) -> str | None:
        if days is None:
            return None
        return (now_date + timedelta(days=days)).isoformat()

    # Load saved future_wallet scenarios for comparison
    db = get_db()
    saved_rows = db.execute(
        "SELECT id, name, params_json, created_at FROM financial_scenarios WHERE user_id = ? AND scenario_type = 'future_wallet' ORDER BY id DESC LIMIT 5",
        (user_id,),
    ).fetchall()

    saved_comparisons = []
    for s_row in saved_rows:
        s_params = json.loads(s_row["params_json"])
        s_daily = max(0.0, float(s_params.get("daily_saving", 0)))
        s_cut = max(0.0, float(s_params.get("spending_cut_pct", 0)))
        s_base = max(0.0, float(s_params.get("current_monthly_savings", baseline_monthly_savings)))
        s_rate = (s_base / 30.0) + s_daily + ((monthly_expenses_ref * (s_cut / 100.0)) / 30.0)
        saved_comparisons.append(
            {
                "id": s_row["id"],
                "name": s_row["name"],
                "daily_saving": s_daily,
                "spending_cut_pct": s_cut,
                "day_30": round(s_rate * 30, 2),
                "day_90": round(s_rate * 90, 2),
                "day_365": round(s_rate * 365, 2),
            }
        )

    return {
        "reporting_currency": currency,
        "is_estimate": True,
        "disclaimer": "Transparent mathematical projection estimate only — not a guaranteed financial return.",
        "inputs": {
            "daily_saving": round(daily_saving, 2),
            "current_monthly_savings": round(baseline_monthly_savings, 2),
            "spending_cut_pct": spending_cut_pct,
            "monthly_cut_gain": monthly_cut_gain,
            "annual_yield_pct": annual_yield_pct,
            "goal_title": goal_title,
            "goal_target": round(goal_target, 2),
            "goal_current": round(goal_current, 2),
            "remaining_goal_need": round(remaining_goal_need, 2),
        },
        "outcomes": {
            "current_scenario": {
                "daily_rate": round(current_daily_rate, 2),
                "day_30": current_proj[30],
                "day_90": current_proj[90],
                "day_365": current_proj[365],
                "days_to_goal": curr_days,
                "estimated_goal_date": date_str(curr_days),
            },
            "simulated_scenario": {
                "daily_rate": round(simulated_daily_rate, 2),
                "day_30": sim_proj[30],
                "day_90": sim_proj[90],
                "day_365": sim_proj[365],
                "days_to_goal": sim_days,
                "estimated_goal_date": date_str(sim_days),
            },
            "extra_30": round(sim_proj[30] - current_proj[30], 2),
            "extra_90": round(sim_proj[90] - current_proj[90], 2),
            "extra_365": round(sim_proj[365] - current_proj[365], 2),
            "days_accelerated": (curr_days - sim_days) if (curr_days is not None and sim_days is not None) else None,
        },
        "timeline": timeline,
        "saved_comparisons": saved_comparisons,
        "formula_notes": (
            f"Simulated Daily Gain = ({round(baseline_monthly_savings, 2)} / 30) + {round(daily_saving, 2)} daily habit "
            f"+ ({round(monthly_cut_gain, 2)} / 30) spending reduction = {round(simulated_daily_rate, 2)} / day"
            + (f" with {annual_yield_pct}% annualized compounding." if annual_yield_pct > 0 else " (0% cash accumulation).")
        ),
    }


def _tx_brief(tx: dict) -> dict:
    return {
        "id": tx["id"],
        "date": tx["tx_date"],
        "category": tx["category"],
        "payment_method": tx["payment_method"],
        "notes": tx["notes"] or tx["category"],
        "converted_amount": tx["converted_amount"],
        "original_amount": tx["original_amount"],
        "original_currency": tx["original_currency"],
    }


def detect_invisible_money(user_id: int) -> dict:
    transactions, currency, _ = fetch_converted_transactions(user_id)
    expenses = [t for t in transactions if t["tx_type"] == "expense"]

    if not expenses:
        return {
            "reporting_currency": currency,
            "has_data": False,
            "total_expenses_analyzed": 0,
            "estimated_monthly_leak": 0.0,
            "estimated_annual_leak": 0.0,
            "insights": [],
            "message": "Add expense transactions to activate the Invisible Money Detector.",
        }

    insights = []
    amounts = [t["converted_amount"] for t in expenses]
    median_amt = statistics.median(amounts) if amounts else 0.0
    small_threshold = max(500.0 if currency == "INR" else 15.0, min(median_amt * 0.85, 1000.0 if currency == "INR" else 30.0))

    # 1. Repeated small purchases (grouped by normalized note or category)
    small_groups = defaultdict(list)
    for tx in expenses:
        if tx["converted_amount"] <= small_threshold:
            key_label = (tx["notes"] or "").strip().lower() or tx["category"].lower()
            small_groups[(key_label, tx["category"])].append(tx)

    for (label, cat), group in sorted(small_groups.items(), key=lambda kv: sum(x["converted_amount"] for x in kv[1]), reverse=True):
        if len(group) >= 3:
            total_drain = round(sum(x["converted_amount"] for x in group), 2)
            avg_amt = round(total_drain / len(group), 2)
            insights.append(
                {
                    "id": f"small-{cat}-{label[:16]}",
                    "type": "repeated_small_purchases",
                    "severity": "medium" if len(group) < 6 else "high",
                    "title": f"Repeated Small Purchases: {group[0]['notes'] or cat}",
                    "summary": f"{len(group)} micro-transactions averaging {avg_amt} {currency} added up to {total_drain} {currency}.",
                    "action": f"Cutting half of these {cat} micro-spends could save ~{round(total_drain * 0.5, 2)} {currency}.",
                    "impact_amount": total_drain,
                    "transaction_count": len(group),
                    "supporting_transactions": [_tx_brief(x) for x in group[:10]],
                }
            )

    # 2. Recurring subscriptions & repeated fixed charges
    sub_txs = [t for t in expenses if t["category"] == "Subscriptions"]
    note_amount_groups = defaultdict(list)
    for tx in expenses:
        norm = ((tx["notes"] or "").strip().lower(), round(tx["converted_amount"], 0), tx["category"])
        if norm[0]:
            note_amount_groups[norm].append(tx)

    recurring_ids = set()
    if sub_txs:
        sub_total = round(sum(x["converted_amount"] for x in sub_txs), 2)
        for x in sub_txs:
            recurring_ids.add(x["id"])
        insights.append(
            {
                "id": "recurring-subscriptions",
                "type": "recurring_subscriptions",
                "severity": "medium",
                "title": f"Active Subscription Footprint ({len(sub_txs)} charges)",
                "summary": f"Subscription charges total {sub_total} {currency} across {len(sub_txs)} recorded billing entries.",
                "action": "Audit unused memberships and pause any subscription you used less than twice this month.",
                "impact_amount": sub_total,
                "transaction_count": len(sub_txs),
                "supporting_transactions": [_tx_brief(x) for x in sub_txs[:10]],
            }
        )

    for (note_txt, amt_round, cat), group in note_amount_groups.items():
        if len(group) >= 2 and cat != "Subscriptions" and not all(x["id"] in recurring_ids for x in group):
            total_rec = round(sum(x["converted_amount"] for x in group), 2)
            insights.append(
                {
                    "id": f"repeat-{note_txt[:15]}-{int(amt_round)}",
                    "type": "recurring_subscriptions",
                    "severity": "low",
                    "title": f"Recurring Pattern: {group[0]['notes']}",
                    "summary": f"Charged {len(group)} times around {amt_round} {currency} ({cat}), totaling {total_rec} {currency}.",
                    "action": "Verify whether this recurring charge is intentional or a hidden auto-renewal.",
                    "impact_amount": total_rec,
                    "transaction_count": len(group),
                    "supporting_transactions": [_tx_brief(x) for x in group[:10]],
                }
            )

    # 3. Increasing category expenses (latest active month vs previous month)
    months_present = sorted({t["tx_date"][:7] for t in expenses})
    if len(months_present) >= 2:
        curr_m = months_present[-1]
        prev_m = months_present[-2]
        curr_cat = defaultdict(list)
        prev_cat = defaultdict(float)
        for t in expenses:
            m = t["tx_date"][:7]
            if m == curr_m:
                curr_cat[t["category"]].append(t)
            elif m == prev_m:
                prev_cat[t["category"]] += t["converted_amount"]

        for cat, txs in curr_cat.items():
            c_sum = sum(x["converted_amount"] for x in txs)
            p_sum = prev_cat.get(cat, 0.0)
            if p_sum > 0 and c_sum > p_sum * 1.15:
                pct_inc = round(((c_sum - p_sum) / p_sum) * 100.0, 1)
                delta = round(c_sum - p_sum, 2)
                insights.append(
                    {
                        "id": f"surge-{cat}",
                        "type": "increasing_category",
                        "severity": "high" if pct_inc >= 40 else "medium",
                        "title": f"Category Surge: {cat} (+{pct_inc}%)",
                        "summary": f"{cat} jumped from {round(p_sum, 2)} {currency} ({prev_m}) to {round(c_sum, 2)} {currency} ({curr_m}).",
                        "action": f"Set a {cat} monthly cap near {round(p_sum * 1.05, 2)} {currency} to reclaim ~{delta} {currency}/mo.",
                        "impact_amount": delta,
                        "transaction_count": len(txs),
                        "supporting_transactions": [_tx_brief(x) for x in txs[:10]],
                    }
                )

    # 4. Unusual spending changes (statistical outliers)
    if len(amounts) >= 5:
        mean_amt = statistics.mean(amounts)
        stdev_amt = statistics.pstdev(amounts)
        cutoff = mean_amt + max(1.5 * stdev_amt, median_amt * 1.2)
        outliers = [t for t in expenses if t["converted_amount"] > cutoff]
        if outliers:
            outlier_total = round(sum(x["converted_amount"] for x in outliers), 2)
            insights.append(
                {
                    "id": "statistical-outliers",
                    "type": "unusual_spending",
                    "severity": "high",
                    "title": f"Unusual High-Value Spikes ({len(outliers)} transactions)",
                    "summary": f"{len(outliers)} expenses exceeded your typical spending baseline ({round(cutoff, 2)} {currency}), totaling {outlier_total} {currency}.",
                    "action": "Review whether these spikes were one-off events or lifestyle creep.",
                    "impact_amount": outlier_total,
                    "transaction_count": len(outliers),
                    "supporting_transactions": [_tx_brief(x) for x in sorted(outliers, key=lambda z: z["converted_amount"], reverse=True)[:10]],
                }
            )

    # 5. Frequent spending patterns (day-of-week & payment method clusters)
    dow_groups = defaultdict(list)
    for tx in expenses:
        try:
            dow = datetime.strptime(tx["tx_date"], "%Y-%m-%d").strftime("%A")
            dow_groups[dow].append(tx)
        except ValueError:
            continue

    if dow_groups:
        top_dow, top_dow_txs = max(dow_groups.items(), key=lambda kv: len(kv[1]))
        if len(top_dow_txs) >= 3:
            dow_total = round(sum(x["converted_amount"] for x in top_dow_txs), 2)
            insights.append(
                {
                    "id": f"pattern-dow-{top_dow}",
                    "type": "frequent_pattern",
                    "severity": "low",
                    "title": f"Peak Spending Day: {top_dow}s",
                    "summary": f"You record the highest expense frequency on {top_dow}s ({len(top_dow_txs)} transactions totaling {dow_total} {currency}).",
                    "action": f"Plan a {top_dow} spend limit before the day begins to curb impulse checkouts.",
                    "impact_amount": dow_total,
                    "transaction_count": len(top_dow_txs),
                    "supporting_transactions": [_tx_brief(x) for x in top_dow_txs[:10]],
                }
            )

    # Calculate estimated monthly invisible money leak from small repeats + subscriptions + surges
    leak_monthly = 0.0
    months_count = max(1, len({t["tx_date"][:7] for t in expenses}))
    for ins in insights:
        if ins["type"] in ("repeated_small_purchases", "recurring_subscriptions"):
            leak_monthly += ins["impact_amount"] / months_count
        elif ins["type"] == "increasing_category":
            leak_monthly += ins["impact_amount"] * 0.5

    return {
        "reporting_currency": currency,
        "has_data": True,
        "total_expenses_analyzed": len(expenses),
        "estimated_monthly_leak": round(leak_monthly, 2),
        "estimated_annual_leak": round(leak_monthly * 12, 2),
        "insights": insights,
    }


def analyze_spending_dna(user_id: int) -> dict:
    summary = build_dashboard_summary(user_id)
    transactions, currency, _ = fetch_converted_transactions(user_id)
    expenses = [t for t in transactions if t["tx_type"] == "expense"]
    incomes = [t for t in transactions if t["tx_type"] == "income"]

    if len(expenses) < 2:
        return {
            "reporting_currency": currency,
            "has_sufficient_data": False,
            "profile_name": "Starter Profile",
            "profile_badge": "Initializing DNA",
            "profile_summary": "Record at least 2 expense transactions to unlock your full Spending DNA sequence.",
            "traits": [],
            "category_distribution": summary["expense_breakdown"],
            "most_frequent_expenses": [],
            "monthly_patterns": summary["monthly_trends"],
            "highest_spending_category": summary["expense_breakdown"][0] if summary["expense_breakdown"] else None,
            "saving_consistency_score": 0,
            "spending_change_percent": 0.0,
            "radar_axes": [],
        }

    total_exp = sum(t["converted_amount"] for t in expenses) or 1.0
    cat_sums = defaultdict(float)
    cat_counts = Counter()
    freq_labels = Counter()
    freq_totals = defaultdict(float)

    for tx in expenses:
        cat_sums[tx["category"]] += tx["converted_amount"]
        cat_counts[tx["category"]] += 1
        label = (tx["notes"] or tx["category"]).strip()
        freq_labels[label] += 1
        freq_totals[label] += tx["converted_amount"]

    distribution = [
        {
            "category": cat,
            "amount": round(val, 2),
            "percentage": round((val / total_exp) * 100.0, 1),
            "count": cat_counts[cat],
        }
        for cat, val in sorted(cat_sums.items(), key=lambda kv: kv[1], reverse=True)
    ]

    most_frequent = [
        {
            "label": label,
            "count": cnt,
            "total_amount": round(freq_totals[label], 2),
        }
        for label, cnt in freq_labels.most_common(5)
    ]

    # Saving consistency across months
    trends = summary["monthly_trends"]
    positive_months = sum(1 for m in trends if m["savings"] > 0)
    consistency_score = round((positive_months / len(trends)) * 100.0) if trends else 0

    # Month-over-month spending change
    spending_change_pct = 0.0
    if len(trends) >= 2 and trends[-2]["expense"] > 0:
        spending_change_pct = round(((trends[-1]["expense"] - trends[-2]["expense"]) / trends[-2]["expense"]) * 100.0, 1)

    top_cat = distribution[0]["category"]
    top_share = distribution[0]["percentage"]
    savings_rate = summary["kpis"]["savings_rate"]

    # Classify profile authentically from metrics
    travel_share = ((cat_sums["Travel"] + cat_sums["Transportation"]) / total_exp) * 100.0
    food_share = (cat_sums["Food"] / total_exp) * 100.0
    digital_share = ((cat_sums["Shopping"] + cat_sums["Subscriptions"] + cat_sums["Entertainment"]) / total_exp) * 100.0

    if savings_rate >= 25 and consistency_score >= 60:
        profile_name = "Smart Saver"
        profile_badge = "Wealth Builder DNA"
        profile_summary = f"Strong {savings_rate}% savings rate with {consistency_score}% monthly consistency. You keep discretionary drift controlled."
    elif travel_share >= 24 or top_cat in ("Travel", "Transportation"):
        profile_name = "Travel Explorer"
        profile_badge = "Mobility & Experience DNA"
        profile_summary = f"{round(travel_share, 1)}% of your outflow powers Travel & Transportation experiences."
    elif food_share >= 28 or top_cat == "Food":
        profile_name = "Food Enthusiast"
        profile_badge = "Culinary & Dining DNA"
        profile_summary = f"Food represents {round(food_share, 1)}% of your total expenses across {cat_counts['Food']} transactions."
    elif digital_share >= 32 or top_cat in ("Shopping", "Subscriptions", "Entertainment"):
        profile_name = "Digital Shopper"
        profile_badge = "Connected Lifestyle DNA"
        profile_summary = f"Shopping, Subscriptions & Entertainment account for {round(digital_share, 1)}% of your spending."
    else:
        profile_name = "Balanced Spender"
        profile_badge = "Equilibrium DNA"
        profile_summary = f"Well-distributed spending across categories, led by {top_cat} at {top_share}%."

    # Radar axes (0-100 normalized scores)
    digital_pay_count = sum(1 for t in expenses if t["payment_method"] in ("UPI", "Credit Card", "Debit Card", "Net Banking"))
    digital_pay_score = round((digital_pay_count / len(expenses)) * 100.0, 1)
    diversification = min(100.0, round((len(cat_sums) / 8.0) * 100.0, 1))
    budget_discipline = max(0.0, min(100.0, round(100.0 - max(0.0, summary["kpis"]["budget_usage_percent"] - 70.0), 1)))

    radar_axes = [
        {"axis": "Saving Consistency", "score": consistency_score},
        {"axis": "Budget Discipline", "score": budget_discipline},
        {"axis": "Digital Velocity", "score": digital_pay_score},
        {"axis": "Category Diversity", "score": diversification},
        {"axis": "Savings Rate", "score": max(0.0, min(100.0, round(savings_rate * 2.0, 1)))},
    ]

    traits = [
        {"label": "Top Category", "value": f"{top_cat} ({top_share}%)"},
        {"label": "Saving Consistency", "value": f"{consistency_score}/100"},
        {"label": "MoM Spend Shift", "value": f"{'+' if spending_change_pct > 0 else ''}{spending_change_pct}%"},
        {"label": "Income Streams", "value": f"{len({i['category'] for i in incomes})} active"},
    ]

    return {
        "reporting_currency": currency,
        "has_sufficient_data": True,
        "profile_name": profile_name,
        "profile_badge": profile_badge,
        "profile_summary": profile_summary,
        "traits": traits,
        "category_distribution": distribution,
        "most_frequent_expenses": most_frequent,
        "monthly_patterns": trends,
        "highest_spending_category": distribution[0],
        "saving_consistency_score": consistency_score,
        "spending_change_percent": spending_change_pct,
        "radar_axes": radar_axes,
    }


def run_financial_time_machine(user_id: int, params: dict) -> dict:
    summary = build_dashboard_summary(user_id)
    currency = summary["reporting_currency"]
    trends = summary["monthly_trends"]

    # Average monthly income and expenses from real DB history (or current month if single month)
    if trends:
        avg_income = sum(m["income"] for m in trends) / len(trends)
        avg_expense = sum(m["expense"] for m in trends) / len(trends)
    else:
        avg_income = summary["kpis"]["month_income"]
        avg_expense = summary["kpis"]["month_expenses"]

    shopping_spend = 0.0
    for item in summary["expense_breakdown"]:
        if item["category"] in ("Shopping", "Entertainment"):
            shopping_spend += item["amount"] / max(1, len(trends))

    shopping_cut_pct = max(0.0, min(100.0, float(params.get("shopping_cut_pct", 30.0))))
    extra_monthly_save = max(0.0, float(params.get("extra_monthly_save", 3000.0 if currency == "INR" else 50.0)))
    daily_spend_cut = max(0.0, float(params.get("daily_spend_cut", 120.0 if currency == "INR" else 3.0)))

    shopping_saved_mo = round(shopping_spend * (shopping_cut_pct / 100.0), 2)
    daily_cut_mo = round(daily_spend_cut * 30.0, 2)

    base_monthly_savings = round(avg_income - avg_expense, 2)

    scenarios = [
        {
            "key": "current",
            "name": "Current Financial Habits",
            "monthly_expense": round(avg_expense, 2),
            "monthly_savings": base_monthly_savings,
            "annual_savings": round(base_monthly_savings * 12, 2),
            "expense_diff": 0.0,
            "description": "Baseline trajectory from your recorded income & expense history.",
        },
        {
            "key": "reduced_shopping",
            "name": f"Reduced Shopping (-{int(shopping_cut_pct)}%)",
            "monthly_expense": round(max(0.0, avg_expense - shopping_saved_mo), 2),
            "monthly_savings": round(base_monthly_savings + shopping_saved_mo, 2),
            "annual_savings": round((base_monthly_savings + shopping_saved_mo) * 12, 2),
            "expense_diff": round(-shopping_saved_mo, 2),
            "description": f"Cuts Shopping & Entertainment by {int(shopping_cut_pct)}%.",
        },
        {
            "key": "increased_savings",
            "name": "Increased Savings Boost",
            "monthly_expense": round(max(0.0, avg_expense - extra_monthly_save), 2),
            "monthly_savings": round(base_monthly_savings + extra_monthly_save, 2),
            "annual_savings": round((base_monthly_savings + extra_monthly_save) * 12, 2),
            "expense_diff": round(-extra_monthly_save, 2),
            "description": f"Transfers an additional {extra_monthly_save} {currency}/mo directly into savings.",
        },
        {
            "key": "reduced_daily",
            "name": f"Reduced Daily Spending (-{daily_spend_cut}/day)",
            "monthly_expense": round(max(0.0, avg_expense - daily_cut_mo), 2),
            "monthly_savings": round(base_monthly_savings + daily_cut_mo, 2),
            "annual_savings": round((base_monthly_savings + daily_cut_mo) * 12, 2),
            "expense_diff": round(-daily_cut_mo, 2),
            "description": f"Trims {daily_spend_cut} {currency} per day (~{daily_cut_mo}/mo) from micro-expenses.",
        },
    ]

    # 12-month projection series
    months_axis = [f"M{i}" for i in range(1, 13)]
    chart_series = {
        sc["key"]: [round(sc["monthly_savings"] * i, 2) for i in range(1, 13)]
        for sc in scenarios
    }

    return {
        "reporting_currency": currency,
        "is_estimate": True,
        "baseline": {
            "avg_monthly_income": round(avg_income, 2),
            "avg_monthly_expense": round(avg_expense, 2),
            "avg_monthly_savings": base_monthly_savings,
        },
        "scenarios": scenarios,
        "months_axis": months_axis,
        "chart_series": chart_series,
    }


def run_stress_test(user_id: int, params: dict) -> dict:
    summary = build_dashboard_summary(user_id)
    currency = summary["reporting_currency"]
    kpis = summary["kpis"]

    base_balance = float(kpis["current_balance"])
    base_income = float(kpis["month_income"])
    base_expense = float(kpis["month_expenses"])
    base_budget = float(kpis["budget_total"])

    expense_surge_pct = max(0.0, min(200.0, float(params.get("expense_surge_pct", 20.0))))
    income_drop_pct = max(0.0, min(100.0, float(params.get("income_drop_pct", 0.0))))
    unexpected_single = max(0.0, float(params.get("unexpected_expense", 5000.0 if currency == "INR" else 100.0)))
    extra_shocks = params.get("extra_shocks", [])
    extra_shocks_total = sum(max(0.0, float(s.get("amount", 0.0))) for s in extra_shocks if isinstance(s, dict))

    stressed_income = round(base_income * (1.0 - income_drop_pct / 100.0), 2)
    recurring_stressed_expense = round(base_expense * (1.0 + expense_surge_pct / 100.0), 2)
    total_one_off_shock = round(unexpected_single + extra_shocks_total, 2)
    total_stressed_outflow = round(recurring_stressed_expense + total_one_off_shock, 2)

    remaining_monthly_savings = round(stressed_income - total_stressed_outflow, 2)
    net_shock_delta = round((base_income - base_expense) - remaining_monthly_savings, 2)
    remaining_balance = round(base_balance - (total_stressed_outflow - base_expense) - (base_income - stressed_income), 2)

    budget_impact_pct = round((total_stressed_outflow / base_budget) * 100.0, 1) if base_budget > 0 else None
    runway_months = round(max(0.0, remaining_balance) / recurring_stressed_expense, 1) if recurring_stressed_expense > 0 else None

    if remaining_balance < 0 or remaining_monthly_savings < -(base_income * 0.25):
        severity = "critical"
        severity_label = "Critical Vulnerability"
    elif remaining_monthly_savings < 0 or (runway_months is not None and runway_months < 2.0):
        severity = "warning"
        severity_label = "Moderate Strain"
    else:
        severity = "resilient"
        severity_label = "Financially Resilient"

    # Build targeted adjustments from actual top discretionary categories
    discretionary = {"Shopping", "Entertainment", "Food", "Travel", "Subscriptions"}
    top_cuts = [
        c for c in summary["month_expense_breakdown"] or summary["expense_breakdown"]
        if c["category"] in discretionary
    ][:3]

    suggestions = []
    for cat_item in top_cuts:
        cut_25 = round(cat_item["amount"] * 0.25, 2)
        suggestions.append(
            f"Trim {cat_item['category']} by 25% to recover ~{cut_25} {currency}/month."
        )
    if remaining_monthly_savings < 0:
        suggestions.append(
            f"Cover the {abs(remaining_monthly_savings)} {currency} monthly deficit by pausing non-essential subscriptions and deferring discretionary buys."
        )
    if not suggestions:
        suggestions.append("Build an Emergency Fund mission equal to at least 3x your monthly expenses.")

    return {
        "reporting_currency": currency,
        "is_estimate": True,
        "baseline": {
            "current_balance": round(base_balance, 2),
            "month_income": round(base_income, 2),
            "month_expenses": round(base_expense, 2),
            "monthly_savings": round(base_income - base_expense, 2),
            "budget_total": round(base_budget, 2),
        },
        "shock_inputs": {
            "expense_surge_pct": expense_surge_pct,
            "income_drop_pct": income_drop_pct,
            "unexpected_expense": unexpected_single,
            "extra_shocks_total": round(extra_shocks_total, 2),
            "total_one_off_shock": total_one_off_shock,
        },
        "results": {
            "stressed_income": stressed_income,
            "recurring_stressed_expense": recurring_stressed_expense,
            "total_stressed_outflow": total_stressed_outflow,
            "remaining_balance": remaining_balance,
            "remaining_monthly_savings": remaining_monthly_savings,
            "net_shock_delta": net_shock_delta,
            "budget_impact_percent": budget_impact_pct,
            "runway_months": runway_months,
            "severity": severity,
            "severity_label": severity_label,
        },
        "suggested_adjustments": suggestions,
    }
