"""Append-only, tenant-local context records for cross-agent continuity.

The caller must pass an authenticated actor identity and a tenant-scoped
connection. This module does not infer identity. It applies a conservative
baseline secret-redaction pass before content or metadata is persisted.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from .redaction import sanitize_context_payload


MAX_CONTEXT_BYTES = 64 * 1024
MAX_CONTEXT_TYPE_LENGTH = 80
MAX_SOURCE_LENGTH = 120
MAX_ID_LENGTH = 128


class ContextError(ValueError):
    """Invalid context operation or conflicting idempotent request."""

    def __init__(self, message: str, code: str = "invalid_context"):
        super().__init__(message)
        self.code = code


def ensure_context_schema(conn) -> None:
    """Create the context table on SQLite or PostgreSQL."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS context_records (
            record_id TEXT PRIMARY KEY,
            context_id TEXT NOT NULL,
            revision INTEGER NOT NULL,
            context_type TEXT NOT NULL,
            content_json TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            source TEXT NOT NULL,
            task_id TEXT,
            session_id TEXT,
            actor_id TEXT NOT NULL,
            metadata_json TEXT NOT NULL,
            idempotency_key TEXT,
            created_at TEXT NOT NULL,
            expires_at REAL,
            supersedes_id TEXT,
            UNIQUE(context_id, revision),
            UNIQUE(actor_id, idempotency_key)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_context_records_lookup "
        "ON context_records(context_id, revision)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_context_records_task "
        "ON context_records(task_id, created_at)"
    )
    conn.commit()


def _json(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ContextError("Context content and metadata must be finite JSON values") from exc


class ContextStore:
    """Append-only context revision store over a tenant-scoped DB connection."""

    def __init__(self, connection):
        self._conn = connection
        ensure_context_schema(connection)

    def append(
        self,
        *,
        actor_id: str,
        context_type: str,
        content: Any,
        source: str,
        context_id: str | None = None,
        task_id: str | None = None,
        session_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        expires_at: float | None = None,
        transactional: bool = True,
    ) -> dict[str, Any]:
        if not isinstance(actor_id, str) or not actor_id.strip() or len(actor_id) > MAX_ID_LENGTH:
            raise ContextError("An authenticated actor identity is required", "invalid_actor")
        if not isinstance(context_type, str) or not context_type.strip() or len(context_type) > MAX_CONTEXT_TYPE_LENGTH:
            raise ContextError("context_type must be a non-empty string of at most 80 characters")
        if not isinstance(source, str) or not source.strip() or len(source) > MAX_SOURCE_LENGTH:
            raise ContextError("source must be a non-empty string of at most 120 characters")
        for name, value in (("context_id", context_id), ("task_id", task_id), ("session_id", session_id)):
            if value is not None and (not isinstance(value, str) or not value.strip() or len(value) > MAX_ID_LENGTH):
                raise ContextError(f"{name} must be a non-empty string of at most 128 characters")
        if idempotency_key is not None and (
            not isinstance(idempotency_key, str) or not idempotency_key.strip() or len(idempotency_key) > 200
        ):
            raise ContextError("idempotency_key must be a non-empty string of at most 200 characters")
        if expires_at is not None and (
            not isinstance(expires_at, (int, float))
            or isinstance(expires_at, bool)
            or not math.isfinite(expires_at)
        ):
            raise ContextError("expires_at must be a finite Unix timestamp")
        if metadata is None:
            metadata = {}
        if not isinstance(metadata, dict):
            raise ContextError("metadata must be a JSON object")
        try:
            content, content_redactions = sanitize_context_payload(content)
            metadata, metadata_redactions = sanitize_context_payload(metadata)
        except ValueError as exc:
            raise ContextError(str(exc), "invalid_context") from exc
        redaction_count = content_redactions + metadata_redactions
        if redaction_count:
            # Reserved server-owned metadata; never trust a caller's value.
            metadata["_cohort_security"] = {
                "redaction_policy": "baseline-v1",
                "redacted_values": redaction_count,
            }
        content_json = _json(content)
        metadata_json = _json(metadata)
        if len(content_json.encode("utf-8")) > MAX_CONTEXT_BYTES:
            raise ContextError("Context content exceeds the 64 KiB limit", "context_too_large")
        digest = hashlib.sha256(content_json.encode("utf-8")).hexdigest()
        requested_context_id = context_id
        context_id = context_id or str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        record_id = str(uuid.uuid4())

        if transactional:
            self._conn.execute("BEGIN IMMEDIATE")
        try:
            if idempotency_key:
                existing = self._conn.execute(
                    "SELECT * FROM context_records WHERE actor_id = ? AND idempotency_key = ?",
                    (actor_id, idempotency_key),
                ).fetchone()
                if existing:
                    if (
                        existing["content_hash"] != digest
                        or existing["context_type"] != context_type
                        or existing["source"] != source
                        or existing["task_id"] != task_id
                        or existing["session_id"] != session_id
                        or existing["metadata_json"] != metadata_json
                        or (requested_context_id is not None and existing["context_id"] != requested_context_id)
                    ):
                        raise ContextError(
                            "Idempotency key was reused for different context content",
                            "idempotency_key_reused",
                        )
                    if transactional:
                        self._conn.commit()
                    return self._serialize(existing)

            previous = self._conn.execute(
                "SELECT record_id, revision FROM context_records "
                "WHERE context_id = ? ORDER BY revision DESC LIMIT 1",
                (context_id,),
            ).fetchone()
            revision = int(previous["revision"]) + 1 if previous else 1
            supersedes_id = previous["record_id"] if previous else None
            self._conn.execute(
                """
                INSERT INTO context_records (
                    record_id, context_id, revision, context_type, content_json,
                    content_hash, source, task_id, session_id, actor_id,
                    metadata_json, idempotency_key, created_at, expires_at, supersedes_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id, context_id, revision, context_type, content_json,
                    digest, source, task_id, session_id, actor_id,
                    metadata_json, idempotency_key, now, expires_at, supersedes_id,
                ),
            )
            row = self._conn.execute(
                "SELECT * FROM context_records WHERE record_id = ?", (record_id,)
            ).fetchone()
            if transactional:
                self._conn.commit()
            return self._serialize(row)
        except BaseException:
            if transactional:
                self._conn.rollback()
            raise

    def latest(self, context_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM context_records WHERE context_id = ? "
            "AND (expires_at IS NULL OR expires_at > ?) "
            "ORDER BY revision DESC LIMIT 1",
            (context_id, time.time()),
        ).fetchone()
        return self._serialize(row) if row else None

    def list_recent(
        self,
        *,
        limit: int = 50,
        task_id: str | None = None,
        session_id: str | None = None,
    ) -> list[dict[str, Any]]:
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 200:
            raise ContextError("limit must be between 1 and 200")
        clauses, params = [], []
        if task_id is not None:
            clauses.append("task_id = ?")
            params.append(task_id)
        if session_id is not None:
            clauses.append("session_id = ?")
            params.append(session_id)
        clauses.append("(expires_at IS NULL OR expires_at > ?)")
        params.append(time.time())
        where = " WHERE " + " AND ".join(clauses)
        params.append(limit)
        rows = self._conn.execute(
            "SELECT * FROM context_records" + where +
            " ORDER BY created_at DESC, revision DESC LIMIT ?", params
        ).fetchall()
        return [self._serialize(row) for row in rows]

    @staticmethod
    def _serialize(row) -> dict[str, Any]:
        return {
            "record_id": row["record_id"],
            "context_id": row["context_id"],
            "revision": int(row["revision"]),
            "context_type": row["context_type"],
            "content": json.loads(row["content_json"]),
            "content_hash": row["content_hash"],
            "source": row["source"],
            "task_id": row["task_id"],
            "session_id": row["session_id"],
            "actor_id": row["actor_id"],
            "metadata": json.loads(row["metadata_json"]),
            "created_at": row["created_at"],
            "expires_at": row["expires_at"],
            "supersedes_id": row["supersedes_id"],
        }
