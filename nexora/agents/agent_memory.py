import json

from nexora.db import get_db


def save_memory(user_id: int, key: str, value: dict | list | str | float | int) -> None:
    db = get_db()
    db.execute(
        """
        INSERT INTO agent_memory (user_id, memory_key, memory_value_json, updated_at)
        VALUES (?, ?, ?, datetime('now'))
        ON CONFLICT(user_id, memory_key) DO UPDATE SET
            memory_value_json = excluded.memory_value_json,
            updated_at = datetime('now')
        """,
        (user_id, key, json.dumps(value)),
    )
    db.commit()


def get_memory(user_id: int, key: str, default=None):
    db = get_db()
    row = db.execute(
        "SELECT memory_value_json FROM agent_memory WHERE user_id = ? AND memory_key = ?",
        (user_id, key),
    ).fetchone()
    if not row:
        return default
    try:
        return json.loads(row["memory_value_json"])
    except json.JSONDecodeError:
        return default


def get_all_memory(user_id: int) -> dict:
    db = get_db()
    rows = db.execute(
        "SELECT memory_key, memory_value_json, updated_at FROM agent_memory WHERE user_id = ? ORDER BY updated_at DESC",
        (user_id,),
    ).fetchall()
    result = {}
    for r in rows:
        try:
            result[r["memory_key"]] = json.loads(r["memory_value_json"])
        except json.JSONDecodeError:
            continue
    return result
