#!/usr/bin/env python3
"""Claude Code lifecycle hook for explicit, privacy-minimized Cohort context sync.

The adapter never reads transcript_path and never stores tool_input/tool_response.
The final assistant message is excluded unless explicitly enabled.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from typing import Any

from cerbere_cohort import CohortClient


def _safe_metadata(event: dict[str, Any]) -> dict[str, Any]:
    """Return a strict allowlist; do not forward arbitrary hook payload fields."""
    metadata: dict[str, Any] = {
        "source": "claude_code",
        "hook_event": event.get("hook_event_name", "unknown"),
    }
    for key in ("source", "model", "agent_type", "agent_id", "session_title", "tool_name", "duration_ms"):
        value = event.get(key)
        if isinstance(value, (str, int, float, bool)) and len(str(value)) <= 160:
            metadata[key] = value

    # The session identifier is needed to correlate events. Do not persist paths.
    session_id = event.get("session_id")
    if isinstance(session_id, str) and len(session_id) <= 128:
        metadata["session_id"] = session_id

    if os.environ.get("COHORT_CLAUDE_CAPTURE_LAST_MESSAGE", "").lower() == "true":
        message = event.get("last_assistant_message")
        if isinstance(message, str):
            metadata["last_assistant_message"] = message[:4000]
    return metadata


def _event_fingerprint(event: dict[str, Any], metadata: dict[str, Any]) -> str:
    # Hash optional text to distinguish turns without storing it by default.
    material = {
        "metadata": metadata,
        "tool_use_id": event.get("tool_use_id"),
        "task_id": event.get("task_id"),
        "last_message_hash": hashlib.sha256(
            str(event.get("last_assistant_message", "")).encode("utf-8")
        ).hexdigest() if event.get("last_assistant_message") else None,
    }
    return hashlib.sha256(
        json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:32]


def handle_hook(event: dict[str, Any], client: Any | None = None) -> str:
    """Persist a bounded event and return optional SessionStart context text."""
    api_url = os.environ.get("COHORT_API_URL")
    token = os.environ.get("COHORT_AGENT_TOKEN")
    organization_id = os.environ.get("COHORT_ORGANIZATION_ID")
    if not api_url or not token or not organization_id:
        raise RuntimeError(
            "Set COHORT_API_URL, COHORT_AGENT_TOKEN and COHORT_ORGANIZATION_ID"
        )

    if client is None:
        client = CohortClient(api_url, token, organization_id=organization_id)

    session_id = event.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        raise ValueError("Claude Code hook payload is missing session_id")

    task_id = os.environ.get("COHORT_TASK_ID") or None
    metadata = _safe_metadata(event)
    if task_id:
        metadata["cohort_task_id"] = task_id[:128]
    fingerprint = _event_fingerprint(event, metadata)
    event_name = str(event.get("hook_event_name") or "unknown")

    client.append_context(
        "claude_code_event",
        {
            "event": event_name,
            "session_id": session_id,
            "task_id": task_id,
            "metadata": metadata,
        },
        context_id=f"claude-code:{hashlib.sha256(session_id.encode('utf-8')).hexdigest()[:16]}:{fingerprint}",
        task_id=task_id,
        session_id=session_id,
        metadata={"adapter": "claude_code", "event": event_name},
        idempotency_key=f"claude-code-{fingerprint}",
    )

    if event_name == "SessionStart":
        bundle = client.resume_context(limit=12, task_id=task_id, session_id=session_id)
        rendered = json.dumps(bundle, ensure_ascii=False, separators=(",", ":"))
        # Keep injected context bounded. The server also enforces its own limits.
        return "Cohort shared context (JSON, bounded):\n" + rendered[:12000]
    return ""


def main() -> int:
    try:
        raw = sys.stdin.read(1_048_577)
        if len(raw) > 1_048_576:
            raise ValueError("Claude Code hook payload exceeds 1 MiB")
        event = json.loads(raw or "{}")
        if not isinstance(event, dict):
            raise ValueError("Claude Code hook payload must be a JSON object")
        output = handle_hook(event)
        if output:
            print(output)
        return 0
    except Exception as exc:
        # Hook failures must not block Claude Code. Emit diagnostics only to stderr.
        print(f"Cohort hook warning: {exc}", file=sys.stderr)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
