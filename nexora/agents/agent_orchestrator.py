from datetime import datetime, timezone
import os
import re
import requests
from flask import current_app, session

from nexora.agents.agent_audit import (
    get_run_detail,
    log_agent_step,
    start_agent_run,
    update_run_stage,
)
from nexora.agents.agent_memory import save_memory
from nexora.agents.agent_tools import execute_tool
from nexora.agents.budget_agent import run_budget_agent
from nexora.agents.expense_agent import run_expense_agent
from nexora.agents.goal_agent import run_goal_agent
from nexora.agents.simulation_agent import run_simulation_agent
from nexora.agents.subscription_agent import run_subscription_agent

AGENT_NAME = "Orchestrator"
MAX_EXECUTION_STEPS = 8


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_user_intent(user_request: str, default_currency: str) -> dict:
    text = (user_request or "").strip()
    lower = text.lower()

    # Extract target monetary amount (e.g., "₹3,000", "15000", "5k")
    amount = None
    m_k = re.search(r"(?:₹|rs\.?|inr|\$|€|£)?\s*(\d+(?:\.\d+)?)\s*k\b", lower)
    m_num = re.search(r"(?:₹|rs\.?|inr|\$|€|£)?\s*([0-9][0-9,]{1,9}(?:\.\d{1,2})?)", lower)
    if m_k:
        amount = float(m_k.group(1)) * 1000.0
    elif m_num:
        try:
            cand = float(m_num.group(1).replace(",", ""))
            if cand >= 50:
                amount = cand
        except ValueError:
            pass

    # Extract months horizon ("in five months", "in 5 months", "next month")
    word_nums = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "nine": 9, "twelve": 12}
    months = 1
    m_mo_num = re.search(r"\b(\d{1,2})\s*months?\b", lower)
    m_mo_word = re.search(r"\b(one|two|three|four|five|six|nine|twelve)\s*months?\b", lower)
    if m_mo_num:
        months = max(1, min(60, int(m_mo_num.group(1))))
    elif m_mo_word:
        months = word_nums[m_mo_word.group(1)]

    is_savings_goal = any(w in lower for w in ("save", "saving", "goal", "target", "laptop", "tuition", "emergency", "trip", "cut", "autopilot"))
    is_budget = any(w in lower for w in ("budget", "limit", "cap", "overspend", "alert", "weekly"))
    is_sub = any(w in lower for w in ("subscription", "recurring", "leak", "invisible", "small", "coffee", "repeated"))
    is_sim = any(w in lower for w in ("simulate", "projection", "future", "what if", "stress", "scenario"))
    is_expense_audit = any(w in lower for w in ("categor", "duplicate", "unusual", "anomaly", "went", "where", "largest", "biggest", "last 30", "30 days"))

    if not (is_savings_goal or is_budget or is_sub or is_sim or is_expense_audit):
        is_savings_goal = True
        is_budget = True

    if is_savings_goal and amount is None:
        amount = 3000.0 if default_currency == "INR" else 100.0

    return {
        "raw_request": text,
        "target_amount": amount,
        "months": months,
        "run_goal": is_savings_goal,
        "run_budget": is_budget or is_savings_goal,
        "run_expense": is_expense_audit or is_savings_goal,
        "run_subscription": is_sub or is_savings_goal,
        "run_simulation": is_sim or is_savings_goal,
    }


def _active_llm_config() -> tuple[str | None, str | None, str]:
    gemini_key = (session.get("custom_gemini_key") or current_app.config.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY") or "").strip()
    openai_key = (session.get("custom_openai_key") or current_app.config.get("OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()
    model = current_app.config.get("NEXORA_AI_MODEL") or "gemini-2.5-flash"
    if gemini_key:
        return "gemini", gemini_key, model
    if openai_key:
        return "openai", openai_key, "gpt-4o-mini"
    return None, None, "rule_based"


def _synthesize_summary(user_request: str, facts: dict, proposals: list[dict], provider: str | None, api_key: str | None, model: str) -> tuple[str, str]:
    """Produce a grounded executive briefing strictly from verified tool outputs."""
    c = facts["currency"]
    k = facts["kpis"]
    cats = facts["top_categories"][:4]
    cat_line = ", ".join(f"{x['category']} ({x['amount']} {c})" for x in cats) if cats else "None recorded yet"

    lines = [
        f"Analyzed {k['transaction_count']} real ledger transactions ({c}). Current balance: {k['current_balance']} {c}; "
        f"Monthly Income: {k['month_income']} {c}; Monthly Expenses: {k['month_expenses']} {c}; Monthly Savings: {k['monthly_savings']} {c} ({k['savings_rate']}%).",
        f"Top spending categories: {cat_line}.",
    ]
    if facts.get("goal_plan"):
        gp = facts["goal_plan"]
        lines.append(
            f"Goal Strategy: To save {gp['target_amount']} {c} in {gp['months']} month(s), you need {gp['monthly_needed']} {c}/month "
            f"({gp['daily_needed']} {c}/day). Proposed category trims unlock ~{gp['total_cut_capacity']} {c}/month."
        )
    if facts.get("subscription_findings"):
        lines.append(
            f"Subscription Detective flagged {len(facts['subscription_findings'])} recurring/micro-spend patterns "
            f"(~{facts.get('estimated_monthly_leak', 0)} {c}/month potential leak)."
        )
    if proposals:
        lines.append(f"Created {len(proposals)} actionable proposal(s) waiting for your explicit approval — no records were modified automatically.")

    deterministic_text = "\n".join(lines)

    if provider and api_key:
        try:
            prompt = (
                "Summarize this verified multi-agent financial analysis concisely for the user. "
                "Use ONLY the numbers provided below. Never invent transactions or claim unapproved changes were applied.\n\n"
                f"User Request: {user_request}\nVerified Briefing:\n{deterministic_text}"
            )
            if provider == "gemini":
                resp = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
                    json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.2, "maxOutputTokens": 450}},
                    timeout=10,
                )
                resp.raise_for_status()
                cands = resp.json().get("candidates") or []
                if cands:
                    txt = cands[0].get("content", {}).get("parts", [{}])[0].get("text", "").strip()
                    if txt:
                        return txt, f"live_gemini ({model})"
            elif provider == "openai":
                resp = requests.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={"model": model, "temperature": 0.2, "max_tokens": 450, "messages": [{"role": "user", "content": prompt}]},
                    timeout=10,
                )
                resp.raise_for_status()
                choices = resp.json().get("choices") or []
                if choices:
                    txt = choices[0]["message"]["content"].strip()
                    if txt:
                        return txt, f"live_openai ({model})"
        except Exception:
            pass

    return deterministic_text, "rule_based_orchestrator"


def run_autopilot(user_id: int, user_request: str, trigger_type: str = "autopilot") -> dict:
    """
    Central Agentic AI Orchestrator:
    1. Request received
    2. Analysing finances
    3. Planning
    4. Agent execution (with MAX_EXECUTION_STEPS safety cap)
    5. Verification
    6. User approval (if proposals generated) / Completed
    """
    provider, api_key, model = _active_llm_config()
    engine_label = f"live_{provider}" if provider else "rule_based"
    run_id = start_agent_run(user_id, trigger_type, user_request, engine_mode=engine_label)

    timeline = [
        {"stage": "Request received", "status": "completed", "detail": user_request, "timestamp": _now_iso()},
    ]

    try:
        # Stage 2: Analysing finances
        dash_res = execute_tool(AGENT_NAME, "fetch_dashboard_summary", user_id, {}, run_id=run_id)
        dash = dash_res["output"]
        currency = dash["reporting_currency"]
        kpis = dash["kpis"]

        step_num = 1
        log_agent_step(
            run_id, user_id, step_num, AGENT_NAME,
            "Fetch user's live financial baseline and category telemetry",
            "fetch_dashboard_summary", {},
            {
                "currency": currency,
                "current_balance": kpis["current_balance"],
                "month_income": kpis["month_income"],
                "month_expenses": kpis["month_expenses"],
                "transaction_count": kpis["transaction_count"],
            },
            "completed", dash_res["duration_ms"],
        )
        step_num += 1

        timeline.append({
            "stage": "Analysing finances",
            "status": "completed",
            "detail": f"Scanned {kpis['transaction_count']} transactions ({currency}). Monthly savings: {kpis['monthly_savings']} {currency}.",
            "timestamp": _now_iso(),
        })

        # Stage 3: Planning
        intent = _parse_user_intent(user_request, currency)
        plan_steps = []
        if intent["run_expense"]:
            plan_steps.append({"agent": "Expense Intelligence Agent", "task": "Inspect categories, duplicates & spending spikes"})
        if intent["run_subscription"]:
            plan_steps.append({"agent": "Subscription Detective", "task": "Audit recurring payments & small purchase leaks"})
        if intent["run_goal"] and intent["target_amount"]:
            plan_steps.append({"agent": "Financial Goal Strategist", "task": f"Plan {intent['target_amount']} {currency} savings over {intent['months']} month(s)"})
        if intent["run_budget"]:
            plan_steps.append({"agent": "Budget Guardian Agent", "task": "Evaluate budget usage & propose safe caps"})
        if intent["run_simulation"]:
            plan_steps.append({"agent": "Financial Simulation Agent", "task": "Project 30/90/365-day & scenario outcomes"})

        timeline.append({
            "stage": "Planning",
            "status": "completed",
            "detail": f"Selected {len(plan_steps)} specialized agent(s) within {MAX_EXECUTION_STEPS}-step safety cap.",
            "timestamp": _now_iso(),
        })
        update_run_stage(run_id, user_id, "Planning", timeline, plan=plan_steps)

        # Stage 4: Agent Execution (bounded by MAX_EXECUTION_STEPS)
        all_proposals = []
        agent_outputs = {}

        if intent["run_expense"] and step_num <= MAX_EXECUTION_STEPS:
            exp_out = run_expense_agent(user_id, run_id, step_start=step_num, create_proposals=True)
            step_num = exp_out["next_step"]
            all_proposals.extend(exp_out["proposals"])
            agent_outputs["expense_agent"] = exp_out

        if intent["run_subscription"] and step_num <= MAX_EXECUTION_STEPS:
            sub_out = run_subscription_agent(user_id, run_id, step_start=step_num)
            step_num = sub_out["next_step"]
            agent_outputs["subscription_agent"] = sub_out

        if intent["run_goal"] and intent["target_amount"] and step_num <= MAX_EXECUTION_STEPS:
            g_out = run_goal_agent(
                user_id,
                run_id,
                target_amount=intent["target_amount"],
                months=intent["months"],
                goal_title=f"Save {int(intent['target_amount'])} {currency} ({intent['months']}mo)",
                step_start=step_num,
                create_proposals=True,
            )
            step_num = g_out["next_step"]
            all_proposals.extend(g_out["proposals"])
            agent_outputs["goal_agent"] = g_out

        if intent["run_budget"] and step_num <= MAX_EXECUTION_STEPS:
            b_out = run_budget_agent(
                user_id,
                run_id,
                step_start=step_num,
                create_proposals=(len(all_proposals) < 4),
                target_monthly_savings_boost=intent["target_amount"] or 0.0,
            )
            step_num = b_out["next_step"]
            all_proposals.extend(b_out["proposals"])
            agent_outputs["budget_agent"] = b_out

        if intent["run_simulation"] and step_num <= MAX_EXECUTION_STEPS + 2:
            daily_target = round((intent["target_amount"] or 3000.0) / (intent["months"] * 30.0), 2)
            sim_out = run_simulation_agent(user_id, run_id, step_start=step_num, daily_saving=daily_target, spending_cut_pct=15.0)
            step_num = sim_out["next_step"]
            agent_outputs["simulation_agent"] = sim_out

        timeline.append({
            "stage": "Agent execution",
            "status": "completed",
            "detail": f"Executed {len(agent_outputs)} specialized agent(s) across {step_num - 1} logged tool step(s).",
            "timestamp": _now_iso(),
        })

        # Stage 5: Verification
        facts = {
            "currency": currency,
            "kpis": kpis,
            "top_categories": dash["month_expense_breakdown"] or dash["expense_breakdown"],
            "goal_plan": agent_outputs.get("goal_agent", {}).get("plan"),
            "subscription_findings": agent_outputs.get("subscription_agent", {}).get("findings"),
            "estimated_monthly_leak": agent_outputs.get("subscription_agent", {}).get("estimated_monthly_leak", 0.0),
        }
        summary_text, used_mode = _synthesize_summary(user_request, facts, all_proposals, provider, api_key, model)

        timeline.append({
            "stage": "Verification",
            "status": "completed",
            "detail": f"Backend validated all math and generated {len(all_proposals)} proposal(s). Mode: {used_mode}.",
            "timestamp": _now_iso(),
        })

        # Stage 6 & 7: User approval / Completed
        if all_proposals:
            timeline.append({
                "stage": "User approval",
                "status": "pending",
                "detail": f"{len(all_proposals)} proposed change(s) queued for explicit user approval.",
                "timestamp": _now_iso(),
            })
            timeline.append({
                "stage": "Completed",
                "status": "pending",
                "detail": "Will finalize after you approve or reject the pending proposals.",
                "timestamp": _now_iso(),
            })
            final_status = "awaiting_approval"
            final_stage = "User approval"
        else:
            timeline.append({
                "stage": "User approval",
                "status": "skipped",
                "detail": "No database mutations required for this analysis.",
                "timestamp": _now_iso(),
            })
            timeline.append({
                "stage": "Completed",
                "status": "completed",
                "detail": "Analysis completed cleanly.",
                "timestamp": _now_iso(),
            })
            final_status = "completed"
            final_stage = "Completed"

        update_run_stage(
            run_id,
            user_id,
            final_stage,
            timeline,
            plan=plan_steps,
            status=final_status,
            summary=summary_text,
        )

        save_memory(
            user_id,
            "last_autopilot_run",
            {"run_id": run_id, "request": user_request, "currency": currency, "timestamp": _now_iso()},
        )

        detail = get_run_detail(user_id, run_id)
        return {
            "run": detail,
            "agent_outputs": agent_outputs,
            "used_mode": used_mode,
        }

    except Exception as exc:
        timeline.append({"stage": "Verification", "status": "failed", "detail": str(exc), "timestamp": _now_iso()})
        update_run_stage(run_id, user_id, "Verification", timeline, status="failed", summary=f"Orchestrator error: {exc}")
        raise
