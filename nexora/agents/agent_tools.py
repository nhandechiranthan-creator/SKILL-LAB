from datetime import datetime, timedelta, timezone
import json
import math
import time
from flask import current_app

from nexora.db import get_db
from nexora.security import sanitize_text, validate_iso_date, validate_month_key
from nexora.services.analytics_service import build_dashboard_summary, fetch_converted_transactions
from nexora.services.intelligence_service import (
    analyze_spending_dna,
    detect_invisible_money,
    run_financial_time_machine,
    run_stress_test,
    simulate_future_wallet,
)


# Explicit least-privilege tool permissions per specialized agent.
AGENT_TOOL_ALLOWLISTS: dict[str, set[str]] = {
    "Expense Intelligence Agent": {
        "fetch_transactions",
        "fetch_dashboard_summary",
        "create_proposal",
    },
    "Budget Guardian Agent": {
        "fetch_dashboard_summary",
        "fetch_transactions",
        "create_proposal",
    },
    "Financial Goal Strategist": {
        "fetch_dashboard_summary",
        "fetch_transactions",
        "simulate_savings_plan",
        "create_proposal",
    },
    "Subscription Detective": {
        "fetch_transactions",
        "detect_invisible_money",
    },
    "Financial Simulation Agent": {
        "fetch_dashboard_summary",
        "run_future_wallet_sim",
        "run_time_machine_sim",
        "run_stress_test_sim",
    },
    "Receipt Intelligence Agent": {
        "create_proposal",
    },
    "Orchestrator": {
        "fetch_dashboard_summary",
        "fetch_transactions",
        "detect_invisible_money",
        "analyze_spending_dna",
    },
}


def execute_tool(agent_name: str, tool_name: str, user_id: int, args: dict | None = None, run_id: int | None = None) -> dict:
    """
    Execute an authorized, user-isolated tool on behalf of an agent.
    Raises PermissionError if the agent lacks permission for the tool.
    """
    args = args or {}
    allowed = AGENT_TOOL_ALLOWLISTS.get(agent_name, set())
    if tool_name not in allowed:
        raise PermissionError(f"Agent '{agent_name}' is not permitted to invoke tool '{tool_name}'.")

    t0 = time.perf_counter()
    if tool_name == "fetch_dashboard_summary":
        out = build_dashboard_summary(user_id, month_key=args.get("month_key"))
    elif tool_name == "fetch_transactions":
        txs, currency, _ = fetch_converted_transactions(user_id)
        days = int(args.get("days", 0) or 0)
        if days > 0:
            cutoff = (datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat()
            txs = [t for t in txs if t["tx_date"] >= cutoff]
        limit = int(args.get("limit", 150) or 150)
        out = {"reporting_currency": currency, "count": len(txs), "transactions": txs[:limit]}
    elif tool_name == "detect_invisible_money":
        out = detect_invisible_money(user_id)
    elif tool_name == "analyze_spending_dna":
        out = analyze_spending_dna(user_id)
    elif tool_name == "simulate_savings_plan":
        out = _tool_simulate_savings_plan(user_id, args)
    elif tool_name == "run_future_wallet_sim":
        out = simulate_future_wallet(user_id, args)
    elif tool_name == "run_time_machine_sim":
        out = run_financial_time_machine(user_id, args)
    elif tool_name == "run_stress_test_sim":
        out = run_stress_test(user_id, args)
    elif tool_name == "create_proposal":
        out = create_proposal(
            user_id=user_id,
            run_id=run_id,
            agent_name=agent_name,
            action_type=args["action_type"],
            title=args["title"],
            rationale=args["rationale"],
            payload=args["payload"],
        )
    else:
        raise ValueError(f"Unknown tool: {tool_name}")

    duration_ms = int((time.perf_counter() - t0) * 1000)
    return {"output": out, "duration_ms": duration_ms}


def _tool_simulate_savings_plan(user_id: int, args: dict) -> dict:
    summary = build_dashboard_summary(user_id)
    currency = summary["reporting_currency"]
    target_amount = max(1.0, float(args.get("target_amount", 5000.0)))
    months = max(1, min(120, int(args.get("months", 1))))

    monthly_needed = round(target_amount / months, 2)
    weekly_needed = round(monthly_needed / 4.33, 2)
    daily_needed = round(monthly_needed / 30.0, 2)

    kpis = summary["kpis"]
    current_monthly_savings = float(kpis["monthly_savings"])
    month_income = float(kpis["month_income"])
    month_expenses = float(kpis["month_expenses"])

    # Use average from trends if current month has 0 income/expenses yet
    trends = summary["monthly_trends"]
    if month_income == 0 and trends:
        month_income = round(sum(m["income"] for m in trends) / len(trends), 2)
        month_expenses = round(sum(m["expense"] for m in trends) / len(trends), 2)
        current_monthly_savings = round(month_income - month_expenses, 2)

    shortfall = max(0.0, round(monthly_needed - max(0.0, current_monthly_savings), 2))
    discretionary = {"Shopping", "Entertainment", "Food", "Subscriptions", "Travel", "Other"}
    cat_source = summary["month_expense_breakdown"] or summary["expense_breakdown"]
    adjustments = []
    covered = 0.0
    for item in cat_source:
        if item["category"] in discretionary and item["amount"] > 0:
            suggested_cut = round(item["amount"] * 0.2, 2)
            if suggested_cut > 0:
                adjustments.append(
                    {
                        "category": item["category"],
                        "current_spend": item["amount"],
                        "suggested_cut": suggested_cut,
                        "new_cap": round(max(0.0, item["amount"] - suggested_cut), 2),
                    }
                )
                covered += suggested_cut
        if covered >= max(shortfall, monthly_needed * 0.5) and len(adjustments) >= 3:
            break

    feasible_with_adjustments = (max(0.0, current_monthly_savings) + covered) >= monthly_needed
    return {
        "reporting_currency": currency,
        "target_amount": round(target_amount, 2),
        "months": months,
        "monthly_needed": monthly_needed,
        "weekly_needed": weekly_needed,
        "daily_needed": daily_needed,
        "current_monthly_savings": round(current_monthly_savings, 2),
        "month_income": round(month_income, 2),
        "month_expenses": round(month_expenses, 2),
        "monthly_shortfall": shortfall,
        "proposed_adjustments": adjustments,
        "total_cut_capacity": round(covered, 2),
        "feasible_now": current_monthly_savings >= monthly_needed,
        "feasible_with_adjustments": feasible_with_adjustments,
    }


def create_proposal(
    user_id: int,
    run_id: int | None,
    agent_name: str,
    action_type: str,
    title: str,
    rationale: str,
    payload: dict,
) -> dict:
    """Create a pending proposal awaiting explicit user approval."""
    db = get_db()
    cur = db.execute(
        """
        INSERT INTO agent_proposals (user_id, run_id, agent_name, action_type, title, rationale, payload_json, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
        """,
        (
            user_id,
            run_id,
            sanitize_text(agent_name, 60),
            sanitize_text(action_type, 50),
            sanitize_text(title, 140),
            sanitize_text(rationale, 500),
            json.dumps(payload),
        ),
    )
    db.commit()
    return {
        "proposal_id": cur.lastrowid,
        "action_type": action_type,
        "title": title,
        "rationale": rationale,
        "payload": payload,
        "status": "pending",
    }


def resolve_proposal(user_id: int, proposal_id: int, decision: str) -> dict:
    """Approve & apply OR reject a pending agent proposal. Strictly user-scoped and backend-validated."""
    decision = decision.strip().lower()
    if decision not in ("approve", "reject"):
        raise ValueError("Decision must be 'approve' or 'reject'.")

    db = get_db()
    row = db.execute(
        "SELECT * FROM agent_proposals WHERE id = ? AND user_id = ?",
        (proposal_id, user_id),
    ).fetchone()
    if not row:
        raise LookupError("Proposal not found.")
    if row["status"] != "pending":
        raise ValueError(f"Proposal already resolved with status '{row['status']}'.")

    if decision == "reject":
        db.execute(
            "UPDATE agent_proposals SET status = 'rejected', execution_result = 'Rejected by user.', resolved_at = datetime('now') WHERE id = ? AND user_id = ?",
            (proposal_id, user_id),
        )
        db.commit()
        return {"id": proposal_id, "status": "rejected", "execution_result": "Rejected by user."}

    payload = json.loads(row["payload_json"] or "{}")
    action_type = row["action_type"]
    result_msg = ""

    try:
        if action_type == "upsert_budget":
            category = sanitize_text(payload.get("category", ""), 40)
            month_key = sanitize_text(payload.get("month_key", ""), 10)
            limit_amount = float(payload.get("limit_amount", 0))
            currency = (payload.get("currency") or "INR").upper()
            allowed_cats = ["Overall"] + current_app.config["EXPENSE_CATEGORIES"]
            if category not in allowed_cats or not validate_month_key(month_key) or limit_amount <= 0:
                raise ValueError("Invalid budget parameters in proposal.")
            db.execute(
                """
                INSERT INTO budgets (user_id, category, month_key, limit_amount, currency)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id, category, month_key) DO UPDATE SET
                    limit_amount = excluded.limit_amount,
                    currency = excluded.currency,
                    updated_at = datetime('now')
                """,
                (user_id, category, month_key, round(limit_amount, 2), currency),
            )
            result_msg = f"Applied {category} budget of {round(limit_amount, 2)} {currency} for {month_key}."

        elif action_type == "create_goal":
            title = sanitize_text(payload.get("title", "Savings Goal"), 80)
            goal_type = sanitize_text(payload.get("goal_type", "Other"), 30)
            target_amount = float(payload.get("target_amount", 0))
            current_amount = float(payload.get("current_amount", 0))
            monthly_contribution = float(payload.get("monthly_contribution", 0))
            currency = (payload.get("currency") or "INR").upper()
            if target_amount <= 0 or len(title) < 2:
                raise ValueError("Invalid goal parameters in proposal.")
            db.execute(
                """
                INSERT INTO goals (user_id, title, goal_type, target_amount, current_amount, monthly_contribution, currency)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, title, goal_type, round(target_amount, 2), round(current_amount, 2), round(monthly_contribution, 2), currency),
            )
            result_msg = f"Created Savings Goal '{title}' targeting {round(target_amount, 2)} {currency}."

        elif action_type == "update_transaction_category":
            tx_id = int(payload.get("transaction_id", 0))
            new_cat = sanitize_text(payload.get("suggested_category", ""), 40)
            if new_cat not in current_app.config["EXPENSE_CATEGORIES"]:
                raise ValueError("Invalid suggested category.")
            cur = db.execute(
                "UPDATE transactions SET category = ?, updated_at = datetime('now') WHERE id = ? AND user_id = ?",
                (new_cat, tx_id, user_id),
            )
            if cur.rowcount == 0:
                raise LookupError("Target transaction not found.")
            result_msg = f"Updated transaction #{tx_id} category to '{new_cat}'."

        elif action_type == "create_transaction_from_receipt":
            amount = float(payload.get("amount", 0))
            currency = (payload.get("currency") or "INR").upper()
            category = sanitize_text(payload.get("category", "Other"), 40)
            payment_method = sanitize_text(payload.get("payment_method", "UPI"), 40)
            tx_date = sanitize_text(payload.get("tx_date", ""), 20)
            notes = sanitize_text(payload.get("notes", "Scanned Receipt"), 240)
            if amount <= 0 or not validate_iso_date(tx_date) or category not in current_app.config["EXPENSE_CATEGORIES"]:
                raise ValueError("Invalid receipt transaction parameters.")
            db.execute(
                """
                INSERT INTO transactions (user_id, tx_type, amount, currency, category, payment_method, tx_date, notes)
                VALUES (?, 'expense', ?, ?, ?, ?, ?, ?)
                """,
                (user_id, round(amount, 2), currency, category, payment_method, tx_date, notes),
            )
            result_msg = f"Recorded verified receipt expense: {round(amount, 2)} {currency} ({category})."

        elif action_type == "flag_duplicate_review":
            result_msg = f"Acknowledged duplicate review for transaction #{payload.get('transaction_id')}; no records deleted."

        else:
            raise ValueError(f"Unsupported proposal action_type: {action_type}")

        db.execute(
            "UPDATE agent_proposals SET status = 'applied', execution_result = ?, resolved_at = datetime('now') WHERE id = ? AND user_id = ?",
            (result_msg, proposal_id, user_id),
        )
        db.commit()
        return {"id": proposal_id, "status": "applied", "execution_result": result_msg}

    except Exception as exc:
        db.execute(
            "UPDATE agent_proposals SET status = 'failed', execution_result = ?, resolved_at = datetime('now') WHERE id = ? AND user_id = ?",
            (str(exc), proposal_id, user_id),
        )
        db.commit()
        raise
