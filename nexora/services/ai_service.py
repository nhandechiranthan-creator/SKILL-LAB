import json
import os
import requests
from flask import current_app, session

from nexora.agents.agent_orchestrator import run_autopilot
from nexora.db import get_db
from nexora.services.analytics_service import build_dashboard_summary
from nexora.services.intelligence_service import analyze_spending_dna, detect_invisible_money


def _build_financial_context(user_id: int) -> dict:
    summary = build_dashboard_summary(user_id)
    invisible = detect_invisible_money(user_id)
    dna = analyze_spending_dna(user_id)
    return {
        "reporting_currency": summary["reporting_currency"],
        "active_month": summary["active_month"],
        "kpis": summary["kpis"],
        "top_categories_all_time": summary["expense_breakdown"][:6],
        "top_categories_this_month": summary["month_expense_breakdown"][:6],
        "payment_breakdown": summary["payment_breakdown"][:6],
        "monthly_trends": summary["monthly_trends"][-6:],
        "budget_alerts": summary["budgets"]["alerts"],
        "goals": summary["goals"][:5],
        "spending_dna": {
            "profile": dna.get("profile_name"),
            "saving_consistency_score": dna.get("saving_consistency_score"),
            "spending_change_percent": dna.get("spending_change_percent"),
        },
        "invisible_money_summary": [
            {"title": i["title"], "summary": i["summary"], "impact_amount": i["impact_amount"]}
            for i in invisible.get("insights", [])[:4]
        ],
    }


def _get_active_api_config() -> tuple[str | None, str | None, str]:
    gemini_key = (session.get("custom_gemini_key") or current_app.config.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY") or "").strip()
    openai_key = (session.get("custom_openai_key") or current_app.config.get("OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()
    model = current_app.config.get("NEXORA_AI_MODEL") or "gemini-2.5-flash"
    if gemini_key:
        return "gemini", gemini_key, model
    if openai_key:
        return "openai", openai_key, "gpt-4o-mini"
    return None, None, "rule_based"


def get_ai_status() -> dict:
    provider, _, model = _get_active_api_config()
    if provider == "gemini":
        return {
            "mode": "live_llm",
            "provider": "Google Gemini API",
            "model": model,
            "label": f"Live AI Engine ({model})",
        }
    if provider == "openai":
        return {
            "mode": "live_llm",
            "provider": "OpenAI API",
            "model": model,
            "label": f"Live AI Engine ({model})",
        }
    return {
        "mode": "rule_based",
        "provider": "Expense Tracker Orchestrator (Rule-Based Demo Mode)",
        "model": "agentic-orchestrator-v2",
        "label": "Rule-Based Demonstration Mode (Agentic Tools Active — No External LLM Key Configured)",
    }


def _call_live_llm(provider: str, api_key: str, model: str, question: str, context: dict) -> str | None:
    system_prompt = (
        "You are NEXORA AI, an intelligent personal finance assistant. "
        "Answer ONLY using the verified JSON financial context provided below. "
        "Never invent transactions, amounts, or percentages. If data is empty or missing, state it honestly. "
        "Be concise, structured, and actionable."
    )
    user_payload = f"Verified User Financial Context (JSON):\n{json.dumps(context, indent=2)}\n\nUser Question: {question}"

    try:
        if provider == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            resp = requests.post(
                url,
                json={
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_payload}]}],
                    "generationConfig": {"temperature": 0.25, "maxOutputTokens": 500},
                },
                timeout=12,
            )
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates") or []
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                if parts and parts[0].get("text"):
                    return parts[0]["text"].strip()
        elif provider == "openai":
            resp = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "temperature": 0.25,
                    "max_tokens": 500,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_payload},
                    ],
                },
                timeout=12,
            )
            resp.raise_for_status()
            data = resp.json()
            choices = data.get("choices") or []
            if choices:
                return choices[0]["message"]["content"].strip()
    except Exception:
        return None
    return None


def _rule_based_answer(question: str, ctx: dict) -> str:
    q = question.lower().strip()
    curr = ctx["reporting_currency"]
    k = ctx["kpis"]
    cats = ctx["top_categories_this_month"] or ctx["top_categories_all_time"]
    trends = ctx["monthly_trends"]

    if k["transaction_count"] == 0:
        return (
            f"You currently have 0 recorded transactions in NEXORA ({curr}). "
            "Add your first income or expense in Transactions, or load the optional Demo Portfolio in Settings, "
            "and I will analyze your real cashflow immediately."
        )

    # 1. Where did my money go / breakdown
    if any(w in q for w in ("where", "went", "go", "breakdown", "split", "spent")):
        if not cats:
            return f"You have {k['total_income']} {curr} in recorded income and 0 expenses so far."
        lines = [f"- **{c['category']}**: {c['amount']} {curr}" for c in cats[:5]]
        return (
            f"Your total recorded expenses are **{k['total_expenses']} {curr}** "
            f"(this month: **{k['month_expenses']} {curr}**). Top spending categories:\n"
            + "\n".join(lines)
        )

    # 2. Biggest expense / highest category
    if any(w in q for w in ("biggest", "highest", "largest", "top", "most")):
        if not cats:
            return "No expense categories recorded yet."
        top = cats[0]
        share = round((top["amount"] / max(1.0, k["month_expenses"] or k["total_expenses"])) * 100.0, 1)
        return (
            f"Your biggest spending category is **{top['category']}** at **{top['amount']} {curr}** "
            f"(~{share}% of your reference expenses). Reducing it by 15% would save ~{round(top['amount'] * 0.15, 2)} {curr}."
        )

    # 3. How much did I save / balance / savings rate
    if any(w in q for w in ("save", "saved", "saving", "balance", "left")):
        return (
            f"This month ({ctx['active_month']}), your income is **{k['month_income']} {curr}** and expenses are **{k['month_expenses']} {curr}**, "
            f"leaving monthly savings of **{k['monthly_savings']} {curr}** (**{k['savings_rate']}%** savings rate). "
            f"Your overall net balance across all records is **{k['current_balance']} {curr}**."
        )

    # 4. Which category increased / trend
    if any(w in q for w in ("increase", "increased", "surge", "jump", "more", "change", "trend")):
        surges = [i for i in ctx["invisible_money_summary"] if "Surge" in i["title"] or "+" in i["title"]]
        if surges:
            bullets = "\n".join(f"- **{s['title']}**: {s['summary']}" for s in surges)
            return f"Based on month-over-month transaction comparisons:\n{bullets}"
        if len(trends) >= 2:
            diff = round(trends[-1]["expense"] - trends[-2]["expense"], 2)
            return (
                f"Overall spending shifted by **{'+' if diff > 0 else ''}{diff} {curr}** from {trends[-2]['month']} "
                f"({trends[-2]['expense']} {curr}) to {trends[-1]['month']} ({trends[-1]['expense']} {curr})."
            )
        return "At least two months of expense history are needed to measure category increases."

    # 5. Improve budget / advice / invisible money / goals
    if any(w in q for w in ("budget", "improve", "cut", "reduce", "tip", "advice", "leak", "subscription")):
        parts = [f"Your current monthly budget usage is **{k['budget_usage_percent']}%** ({k['budget_spent']} / {k['budget_total']} {curr})."]
        if ctx["budget_alerts"]:
            parts.append("Budget alerts: " + "; ".join(a["message"] for a in ctx["budget_alerts"]) + ".")
        if ctx["invisible_money_summary"]:
            parts.append("Key optimization opportunities detected in your records:")
            for ins in ctx["invisible_money_summary"][:3]:
                parts.append(f"- **{ins['title']}**: {ins['summary']}")
        elif cats:
            parts.append(f"Focusing on your top category (**{cats[0]['category']}**, {cats[0]['amount']} {curr}) offers the largest savings lever.")
        return "\n".join(parts)

    if any(w in q for w in ("goal", "mission", "target")):
        if not ctx["goals"]:
            return "You haven't created any Savings Missions yet. Head to Savings Missions to set a target for Laptop, Travel, or Emergency Fund."
        lines = [f"- **{g['title']}**: {g['current_amount']} / {g['target_amount']} {curr} ({g['progress_percent']}%)" for g in ctx["goals"]]
        return "Your active Savings Missions:\n" + "\n".join(lines)

    # Default structured summary
    top_str = f"{cats[0]['category']} ({cats[0]['amount']} {curr})" if cats else "None yet"
    return (
        f"Here is your live financial snapshot ({ctx['active_month']}, {curr}):\n"
        f"- **Current Balance**: {k['current_balance']} {curr}\n"
        f"- **Monthly Income / Expenses**: {k['month_income']} / {k['month_expenses']} {curr}\n"
        f"- **Monthly Savings**: {k['monthly_savings']} {curr} ({k['savings_rate']}%)\n"
        f"- **Top Expense Category**: {top_str}\n"
        f"- **Spending DNA Profile**: {ctx['spending_dna']['profile']}\n\n"
        "Ask me specific questions like: *\"Where did my money go?\"*, *\"What is my biggest expense?\"*, "
        "*\"Which category increased?\"*, or *\"How can I improve my budget?\"*."
    )


def ask_nexora_assistant(user_id: int, question: str) -> dict:
    db = get_db()
    ctx = _build_financial_context(user_id)
    provider, api_key, model = _get_active_api_config()
    q_lower = question.lower()

    # Route goal-planning / action / 30-day audit prompts through the real Central Agent Orchestrator
    is_orchestrated_task = any(
        kw in q_lower
        for kw in ("plan", "save ₹", "save rs", "save ", "autopilot", "30 days", "last 30", "audit", "optimize", "proposal")
    )

    orchestrated_run = None
    answer = None
    engine_mode = "rule_based"
    engine_label = "Rule-Based Demonstration Mode (Agentic Tools Active)"

    if is_orchestrated_task:
        orch = run_autopilot(user_id, question, trigger_type="assistant")
        orchestrated_run = orch["run"]
        answer = orchestrated_run["summary"]
        if provider:
            engine_mode = f"live_{provider}"
            engine_label = f"Agentic Orchestrator + {provider.title()} ({model})"
        else:
            engine_mode = "rule_based"
            engine_label = "Agentic Orchestrator (Rule-Based Demonstration Mode)"
    else:
        if provider and api_key:
            llm_reply = _call_live_llm(provider, api_key, model, question, ctx)
            if llm_reply:
                answer = llm_reply
                engine_mode = f"live_{provider}"
                engine_label = f"Live AI Engine ({provider.title()} / {model})"

        if not answer:
            answer = _rule_based_answer(question, ctx)
            if provider and api_key:
                engine_label = "Rule-Based Fallback (Live AI API unavailable)"

    db.execute(
        "INSERT INTO ai_chat_history (user_id, role, message, engine_mode) VALUES (?, 'user', ?, ?)",
        (user_id, question, engine_mode),
    )
    db.execute(
        "INSERT INTO ai_chat_history (user_id, role, message, engine_mode) VALUES (?, 'assistant', ?, ?)",
        (user_id, answer, engine_mode),
    )
    db.commit()

    return {
        "answer": answer,
        "engine_mode": engine_mode,
        "engine_label": engine_label,
        "context_currency": ctx["reporting_currency"],
        "orchestrated_run": orchestrated_run,
    }


def get_chat_history(user_id: int, limit: int = 30) -> list[dict]:
    db = get_db()
    rows = db.execute(
        "SELECT id, role, message, engine_mode, created_at FROM ai_chat_history WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    return [dict(r) for r in reversed(rows)]
