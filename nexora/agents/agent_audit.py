import json
from datetime import datetime, timezone

from nexora.db import get_db


def start_agent_run(user_id: int, trigger_type: str, user_request: str, engine_mode: str = "rule_based") -> int:
    db = get_db()
    timeline = [
        {
            "stage": "Request received",
            "status": "completed",
            "detail": f"Received {trigger_type} request.",
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
    ]
    cur = db.execute(
        """
        INSERT INTO agent_runs (user_id, trigger_type, user_request, status, timeline_stage, timeline_json, engine_mode)
        VALUES (?, ?, ?, 'running', 'Request received', ?, ?)
        """,
        (user_id, trigger_type, user_request, json.dumps(timeline), engine_mode),
    )
    db.commit()
    return cur.lastrowid


def update_run_stage(
    run_id: int,
    user_id: int,
    stage: str,
    timeline: list[dict],
    plan: list[dict] | None = None,
    status: str | None = None,
    summary: str | None = None,
) -> None:
    db = get_db()
    fields = ["timeline_stage = ?", "timeline_json = ?"]
    values: list = [stage, json.dumps(timeline)]
    if plan is not None:
        fields.append("plan_json = ?")
        values.append(json.dumps(plan))
    if status is not None:
        fields.append("status = ?")
        values.append(status)
        if status in ("completed", "awaiting_approval", "failed"):
            fields.append("completed_at = datetime('now')")
    if summary is not None:
        fields.append("summary = ?")
        values.append(summary)

    values.extend([run_id, user_id])
    db.execute(f"UPDATE agent_runs SET {', '.join(fields)} WHERE id = ? AND user_id = ?", tuple(values))
    db.commit()


def log_agent_step(
    run_id: int,
    user_id: int,
    step_order: int,
    agent_name: str,
    task_desc: str,
    tool_name: str,
    tool_input: dict,
    tool_output: dict,
    status: str = "completed",
    duration_ms: int = 0,
) -> int:
    db = get_db()
    cur = db.execute(
        """
        INSERT INTO agent_steps (
            run_id, user_id, step_order, agent_name, task_desc, tool_name,
            tool_input_json, tool_output_json, status, duration_ms
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            user_id,
            step_order,
            agent_name,
            task_desc,
            tool_name,
            json.dumps(tool_input),
            json.dumps(tool_output),
            status,
            duration_ms,
        ),
    )
    db.commit()
    return cur.lastrowid


def get_run_detail(user_id: int, run_id: int) -> dict | None:
    db = get_db()
    row = db.execute(
        "SELECT * FROM agent_runs WHERE id = ? AND user_id = ?",
        (run_id, user_id),
    ).fetchone()
    if not row:
        return None
    run = dict(row)
    run["timeline"] = json.loads(run.pop("timeline_json") or "[]")
    run["plan"] = json.loads(run.pop("plan_json") or "[]")

    step_rows = db.execute(
        "SELECT * FROM agent_steps WHERE run_id = ? AND user_id = ? ORDER BY step_order ASC",
        (run_id, user_id),
    ).fetchall()
    steps = []
    for s in step_rows:
        sd = dict(s)
        sd["tool_input"] = json.loads(sd.pop("tool_input_json") or "{}")
        sd["tool_output"] = json.loads(sd.pop("tool_output_json") or "{}")
        steps.append(sd)
    run["steps"] = steps

    prop_rows = db.execute(
        "SELECT * FROM agent_proposals WHERE run_id = ? AND user_id = ? ORDER BY id ASC",
        (run_id, user_id),
    ).fetchall()
    props = []
    for p in prop_rows:
        pd = dict(p)
        pd["payload"] = json.loads(pd.pop("payload_json") or "{}")
        props.append(pd)
    run["proposals"] = props
    return run


def get_recent_runs(user_id: int, limit: int = 12) -> list[dict]:
    db = get_db()
    rows = db.execute(
        "SELECT id FROM agent_runs WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    return [detail for r in rows if (detail := get_run_detail(user_id, r["id"]))]


def list_proposals(user_id: int, status: str | None = None) -> list[dict]:
    db = get_db()
    if status:
        rows = db.execute(
            "SELECT * FROM agent_proposals WHERE user_id = ? AND status = ? ORDER BY id DESC",
            (user_id, status),
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT * FROM agent_proposals WHERE user_id = ? ORDER BY id DESC LIMIT 40",
            (user_id,),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["payload"] = json.loads(d.pop("payload_json") or "{}")
        out.append(d)
    return out
