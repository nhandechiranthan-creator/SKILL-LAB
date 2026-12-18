from datetime import datetime, timedelta, timezone

from nexora.agents.agent_audit import log_agent_step
from nexora.agents.agent_tools import execute_tool

AGENT_NAME = "Budget Guardian Agent"


def run_budget_agent(
    user_id: int,
    run_id: int,
    step_start: int = 1,
    create_proposals: bool = True,
    target_monthly_savings_boost: float = 0.0,
) -> dict:
    """Monitor monthly/category budgets, build weekly summary, and propose safe budget adjustments."""
    step = step_start
    dash_res = execute_tool(AGENT_NAME, "fetch_dashboard_summary", user_id, {}, run_id=run_id)
    dash = dash_res["output"]
    currency = dash["reporting_currency"]
    budgets_info = dash["budgets"]
    active_month = dash["active_month"]

    log_agent_step(
        run_id, user_id, step, AGENT_NAME,
        "Audit monthly and category budget limits against live spending",
        "fetch_dashboard_summary", {"month": active_month},
        {
            "budget_total": budgets_info["total_budget"],
            "budget_spent": budgets_info["total_spent"],
            "usage_percent": budgets_info["usage_percent"],
            "alerts_count": len(budgets_info["alerts"]),
        },
        "completed", dash_res["duration_ms"],
    )
    step += 1

    # Weekly summary (last 7 days)
    wk_res = execute_tool(AGENT_NAME, "fetch_transactions", user_id, {"days": 7, "limit": 200}, run_id=run_id)
    wk_txs = wk_res["output"]["transactions"]
    wk_expense = round(sum(t["converted_amount"] for t in wk_txs if t["tx_type"] == "expense"), 2)
    wk_income = round(sum(t["converted_amount"] for t in wk_txs if t["tx_type"] == "income"), 2)
    log_agent_step(
        run_id, user_id, step, AGENT_NAME,
        "Compute 7-day weekly cashflow summary",
        "fetch_transactions", {"days": 7},
        {"weekly_income": wk_income, "weekly_expense": wk_expense, "tx_count": len(wk_txs)},
        "completed", wk_res["duration_ms"],
    )
    step += 1

    proposals = []
    recommendations = []
    existing_map = {b["category"]: b for b in budgets_info["budgets"]}

    # Suggest adjustments for exceeded / approaching categories OR unbudgeted top discretionary spend
    discretionary = {"Shopping", "Food", "Entertainment", "Travel", "Subscriptions"}
    cat_spend_list = dash["month_expense_breakdown"] or dash["expense_breakdown"]

    if create_proposals:
        # Check exceeded category budgets -> propose disciplined cap for next/current month
        for b in budgets_info["budgets"]:
            if b["category"] != "Overall" and b["status"] in ("exceeded", "warning"):
                rec_limit = round(max(b["limit_amount"] * 0.9 if target_monthly_savings_boost > 0 else b["spent_amount"] * 0.95, 500.0 if currency == "INR" else 20.0), 2)
                recommendations.append(
                    f"{b['category']} is at {b['usage_percent']}% ({b['spent_amount']} / {b['limit_amount']} {currency})."
                )
                prop = execute_tool(
                    AGENT_NAME,
                    "create_proposal",
                    user_id,
                    {
                        "action_type": "upsert_budget",
                        "title": f"Adjust {b['category']} monthly budget cap to {rec_limit} {currency}",
                        "rationale": f"{b['category']} reached {b['usage_percent']}% usage ({b['spent_amount']} {currency} spent). Updating cap helps contain drift.",
                        "payload": {
                            "category": b["category"],
                            "month_key": active_month,
                            "limit_amount": rec_limit,
                            "currency": currency,
                        },
                    },
                    run_id=run_id,
                )
                proposals.append(prop["output"])
                log_agent_step(
                    run_id, user_id, step, AGENT_NAME,
                    f"Propose budget update for {b['category']}",
                    "create_proposal", {"category": b["category"], "limit": rec_limit},
                    prop["output"], "completed", prop["duration_ms"],
                )
                step += 1

        # If no category proposals created yet, propose a guardrail on top unbudgeted discretionary category
        if not proposals:
            for item in cat_spend_list:
                if item["category"] in discretionary and item["category"] not in existing_map:
                    cap = round(item["amount"] * 0.85, 2)
                    if cap > 0:
                        prop = execute_tool(
                            AGENT_NAME,
                            "create_proposal",
                            user_id,
                            {
                                "action_type": "upsert_budget",
                                "title": f"Set {item['category']} guardrail budget at {cap} {currency}",
                                "rationale": f"No active budget set for {item['category']} (currently {item['amount']} {currency}). A 15% trim unlocks {round(item['amount'] - cap, 2)} {currency}.",
                                "payload": {
                                    "category": item["category"],
                                    "month_key": active_month,
                                    "limit_amount": cap,
                                    "currency": currency,
                                },
                            },
                            run_id=run_id,
                        )
                        proposals.append(prop["output"])
                        log_agent_step(
                            run_id, user_id, step, AGENT_NAME,
                            f"Propose new guardrail budget for {item['category']}",
                            "create_proposal", {"category": item["category"], "limit": cap},
                            prop["output"], "completed", prop["duration_ms"],
                        )
                        step += 1
                        break

    return {
        "agent": AGENT_NAME,
        "next_step": step,
        "reporting_currency": currency,
        "active_month": active_month,
        "weekly_summary": {
            "income": wk_income,
            "expense": wk_expense,
            "net": round(wk_income - wk_expense, 2),
            "transaction_count": len(wk_txs),
        },
        "alerts": budgets_info["alerts"],
        "recommendations": recommendations,
        "proposals": proposals,
    }
