"""One JSONL line per tool call. See CLAUDE.md section 10."""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LOG_PATH = Path(__file__).parent / "logs" / "audit.jsonl"


def log_call(
    tool: str,
    status: str,
    user_question: str | None = None,
    intent: str | None = None,
    saved_query: str | None = None,
    params: dict[str, Any] | None = None,
    sql: str | None = None,
    error: str | None = None,
    row_count: int | None = None,
    duration_ms: float | None = None,
    query_id: str | None = None,
) -> None:
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "tool": tool,
        "user_question": user_question,
        "intent": intent,
        "saved_query": saved_query,
        "params": params,
        "sql": sql,
        "status": status,
        "error": error,
        "row_count": row_count,
        "duration_ms": duration_ms,
        "query_id": query_id,
    }
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG_PATH, "a") as f:
        f.write(json.dumps(entry) + "\n")
