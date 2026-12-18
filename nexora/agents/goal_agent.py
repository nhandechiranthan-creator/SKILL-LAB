from datetime import datetime, timezone

from nexora.agents.agent_audit import log_agent_step
from nexora.agents.agent_tools import execute_tool

AGENT_NAME = "Financial Goal Strategist"


def run_goal_agent(
    user_id: int,
    run_id: int,
    target_amount: float,
    months: int = 1,
    goal_title: str = "Autopilot Savings Plan",
    step_start: int = 1,
    create_proposals: bool = True,
) -> dict:
    """Calculate required savings pace, analyze cuts, and draft goal + budget proposals for approval."""
    step = step_start
    sim_res = execute_tool(
        AGENT_NAME,
        "simulate_savings_plan",
        user_id,
        {"target_amount": target_amount, "months": months},
        run_id=run_id,
    )
    plan_data = sim_res["output"]
    currency = plan_data["reporting_currency"]

    log_agent_step(
        run_id, user_id, step, AGENT_NAME,
        f"Calculate feasibility & category cuts for saving {target_amount} {currency} in {months} month(s)",
        "simulate_savings_plan", {"target_amount": target_amount, "months": months},
        {
            "monthly_needed": plan_data["monthly_needed"],
            "current_monthly_savings": plan_data["current_monthly_savings"],
            "feasible_now": plan_data["feasible_now"],
            "feasible_with_adjustments": plan_data["feasible_with_adjustments"],
        },
        "completed", sim_res["duration_ms"],
    )
    step += 1

    proposals = []
    if create_proposals:
        goal_prop = execute_tool(
            AGENT_NAME,
            "create_proposal",
            user_id,
            {
                "action_type": "create_goal",
                "title": f"Create Savings Goal: {goal_title} ({plan_data['target_amount']} {currency})",
                "rationale": (
                    f"Target {plan_data['target_amount']} {currency} over {months} month(s) requires "
                    f"{plan_data['monthly_needed']} {currency}/month ({plan_data['daily_needed']} {currency}/day)."
                ),
                "payload": {
                    "title": goal_title[:75],
                    "goal_type": "Other",
                    "target_amount": plan_data["target_amount"],
                    "current_amount": 0,
                    "monthly_contribution": plan_data["monthly_needed"],
                    "currency": currency,
                },
            },
            run_id=run_id,
        )
        proposals.append(goal_prop["output"])
        log_agent_step(
            run_id, user_id, step, AGENT_NAME,
            "Draft savings goal for user approval",
            "create_proposal", {"goal_title": goal_title, "target_amount": plan_data["target_amount"]},
            goal_prop["output"], "completed", goal_prop["duration_ms"],
        )
        step += 1

        active_month = datetime.now(timezone.utc).strftime("%Y-%m")
        for adj in plan_data["proposed_adjustments"][:2]:
            if adj["new_cap"] > 0:
                b_prop = execute_tool(
                    AGENT_NAME,
                    "create_proposal",
                    user_id,
                    {
                        "action_type": "upsert_budget",
                        "title": f"Cap {adj['category']} at {adj['new_cap']} {currency} (save {adj['suggested_cut']} {currency})",
                        "rationale": f"Reduces {adj['category']} spend by 20% from {adj['current_spend']} {currency} to help fund your {goal_title}.",
                        "payload": {
                            "category": adj["category"],
                            "month_key": active_month,
                            "limit_amount": adj["new_cap"],
                            "currency": currency,
                        },
                    },
                    run_id=run_id,
                )
                proposals.append(b_prop["output"])
                log_agent_step(
                    run_id, user_id, step, AGENT_NAME,
                    f"Propose {adj['category']} budget reduction",
                    "create_proposal", {"category": adj["category"], "new_cap": adj["new_cap"]},
                    b_prop["output"], "completed", b_prop["duration_ms"],
                )
                step += 1

    return {
        "agent": AGENT_NAME,
        "next_step": step,
        "plan": plan_data,
        "proposals": proposals,
    }
