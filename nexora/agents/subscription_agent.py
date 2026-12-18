from nexora.agents.agent_audit import log_agent_step
from nexora.agents.agent_tools import execute_tool

AGENT_NAME = "Subscription Detective"


def run_subscription_agent(user_id: int, run_id: int, step_start: int = 1) -> dict:
    """Detect recurring charges, repeated small purchases, and rising recurring expenses with transaction evidence."""
    step = step_start
    inv_res = execute_tool(AGENT_NAME, "detect_invisible_money", user_id, {}, run_id=run_id)
    inv = inv_res["output"]

    log_agent_step(
        run_id, user_id, step, AGENT_NAME,
        "Scan ledger for recurring subscriptions, micro-spends, and rising costs",
        "detect_invisible_money", {},
        {
            "insights_found": len(inv.get("insights", [])),
            "estimated_monthly_leak": inv.get("estimated_monthly_leak", 0),
        },
        "completed", inv_res["duration_ms"],
    )
    step += 1

    recurring_findings = [
        ins for ins in inv.get("insights", [])
        if ins["type"] in ("recurring_subscriptions", "repeated_small_purchases", "increasing_category")
    ]

    return {
        "agent": AGENT_NAME,
        "next_step": step,
        "reporting_currency": inv["reporting_currency"],
        "estimated_monthly_leak": inv.get("estimated_monthly_leak", 0.0),
        "estimated_annual_leak": inv.get("estimated_annual_leak", 0.0),
        "findings": recurring_findings,
    }
