from nexora.agents.agent_audit import log_agent_step
from nexora.agents.agent_tools import execute_tool

AGENT_NAME = "Financial Simulation Agent"


def run_simulation_agent(
    user_id: int,
    run_id: int,
    step_start: int = 1,
    daily_saving: float = 100.0,
    spending_cut_pct: float = 15.0,
) -> dict:
    """Run Future Wallet & Time Machine projections backed by user ledger averages."""
    step = step_start
    fw_res = execute_tool(
        AGENT_NAME,
        "run_future_wallet_sim",
        user_id,
        {"daily_saving": daily_saving, "spending_cut_pct": spending_cut_pct},
        run_id=run_id,
    )
    fw = fw_res["output"]

    log_agent_step(
        run_id, user_id, step, AGENT_NAME,
        "Simulate 30/90/365-day savings trajectory",
        "run_future_wallet_sim", {"daily_saving": daily_saving, "spending_cut_pct": spending_cut_pct},
        {
            "day_30": fw["outcomes"]["simulated_scenario"]["day_30"],
            "day_90": fw["outcomes"]["simulated_scenario"]["day_90"],
            "day_365": fw["outcomes"]["simulated_scenario"]["day_365"],
        },
        "completed", fw_res["duration_ms"],
    )
    step += 1

    tm_res = execute_tool(
        AGENT_NAME,
        "run_time_machine_sim",
        user_id,
        {"shopping_cut_pct": 30, "daily_spend_cut": daily_saving},
        run_id=run_id,
    )
    log_agent_step(
        run_id, user_id, step, AGENT_NAME,
        "Compare alternative spending scenarios in Time Machine",
        "run_time_machine_sim", {"shopping_cut_pct": 30, "daily_spend_cut": daily_saving},
        {"scenarios_count": len(tm_res["output"]["scenarios"])},
        "completed", tm_res["duration_ms"],
    )
    step += 1

    return {
        "agent": AGENT_NAME,
        "next_step": step,
        "future_wallet": fw,
        "time_machine": tm_res["output"],
    }
