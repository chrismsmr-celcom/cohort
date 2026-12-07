"""Deterministic, bounded resume bundles built from persisted context records."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def build_resume_bundle(
    records: list[dict[str, Any]],
    *,
    task_id: str | None = None,
    session_id: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Return the newest revision of each context, with explicit freshness metadata."""
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50")

    latest_by_context: dict[str, dict[str, Any]] = {}
    for record in records:
        # Workspace-wide context is shared into every task/session resume pack.
        # Context explicitly attached to another task or session is excluded.
        if task_id is not None and record.get("task_id") not in (None, task_id):
            continue
        if session_id is not None and record.get("session_id") not in (None, session_id):
            continue
        context_id = record.get("context_id")
        if not isinstance(context_id, str) or not context_id:
            continue
        current = latest_by_context.get(context_id)
        if current is None or (
            int(record.get("revision", 0)), str(record.get("created_at", ""))
        ) > (
            int(current.get("revision", 0)), str(current.get("created_at", ""))
        ):
            latest_by_context[context_id] = record

    ordered = sorted(
        latest_by_context.values(),
        key=lambda item: (str(item.get("created_at", "")), int(item.get("revision", 0))),
        reverse=True,
    )
    selected = ordered[:limit]
    generated_at = datetime.now(timezone.utc).isoformat()
    newest_created_at = selected[0].get("created_at") if selected else None
    return {
        "schema_version": "cohort.resume.v1",
        "generated_at": generated_at,
        "filters": {"task_id": task_id, "session_id": session_id},
        "count": len(selected),
        "omitted_count": max(0, len(ordered) - len(selected)),
        "freshness": {
            "newest_record_at": newest_created_at,
            "is_empty": not bool(selected),
        },
        "records": [
            {
                "context_id": item["context_id"],
                "revision": item["revision"],
                "context_type": item["context_type"],
                "content": item["content"],
                "source": item["source"],
                "actor_id": item["actor_id"],
                "task_id": item.get("task_id"),
                "session_id": item.get("session_id"),
                "metadata": item.get("metadata", {}),
                "created_at": item["created_at"],
                "content_hash": item["content_hash"],
            }
            for item in selected
        ],
    }
