"""Public synchronous Python client for the Cohort HTTP API.

The client uses only the Python standard library. It does not capture private
agent conversations: callers explicitly persist checkpoints and request a
resume bundle when work is handed off.
"""
from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


class CohortAPIError(RuntimeError):
    """An HTTP or transport error returned by the Cohort API."""

    def __init__(self, message: str, *, status_code: int | None = None, detail: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.detail = detail


class CohortClient:
    """Small public client for context continuity and task handoff."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        organization_id: str | None = None,
        timeout: float = 15.0,
    ) -> None:
        if not isinstance(base_url, str) or not base_url.strip():
            raise ValueError("base_url is required")
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("api_key is required")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key.strip()
        self.organization_id = organization_id
        self.timeout = timeout

    def _request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        query: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        if query:
            encoded = urlencode({key: value for key, value in query.items() if value is not None})
            if encoded:
                url = f"{url}?{encoded}"
        headers = {"Authorization": f"Bearer {self.api_key}", "Accept": "application/json"}
        if self.organization_id:
            headers["X-Organization-ID"] = self.organization_id
        data = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        request = Request(url, data=data, headers=headers, method=method.upper())
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
                return json.loads(raw.decode("utf-8")) if raw else None
        except HTTPError as exc:
            raw = exc.read()
            try:
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except (UnicodeDecodeError, json.JSONDecodeError):
                body = {"message": raw.decode("utf-8", errors="replace")}
            detail = body.get("detail", body) if isinstance(body, dict) else body
            message = detail.get("message", str(detail)) if isinstance(detail, dict) else str(detail)
            raise CohortAPIError(
                message or f"Cohort API returned HTTP {exc.code}",
                status_code=exc.code,
                detail=detail,
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise CohortAPIError(f"Unable to reach Cohort API: {exc}") from exc

    def append_context(
        self,
        context_type: str,
        content: Any,
        *,
        context_id: str | None = None,
        task_id: str | None = None,
        session_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Persist a checkpoint or project fact in the shared context store."""
        return self._request(
            "POST",
            "/api/context",
            payload={
                "context_type": context_type,
                "content": content,
                "context_id": context_id,
                "task_id": task_id,
                "session_id": session_id,
                "metadata": metadata or {},
            },
            idempotency_key=idempotency_key,
        )

    def list_context(
        self, *, limit: int = 50, task_id: str | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET", "/api/context",
            query={"limit": limit, "task_id": task_id, "session_id": session_id},
        )

    def get_context(self, context_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/context/{quote(context_id, safe='')}")

    def resume_context(
        self, *, limit: int = 20, task_id: str | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        """Fetch the bounded resume bundle for a task/session handoff."""
        return self._request(
            "GET", "/api/context/resume",
            query={"limit": limit, "task_id": task_id, "session_id": session_id},
        )

    def create_task(
        self, title: str, *, payload: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST", "/api/tasks",
            payload={"title": title, "payload": payload or {}},
            idempotency_key=idempotency_key,
        )

    def claim_task(
        self, task_id: str, agent_id: str, *, lease_seconds: float = 60,
    ) -> dict[str, Any]:
        """Claim a task; the API response includes its resume_bundle."""
        return self._request(
            "POST", f"/api/tasks/{quote(task_id, safe='')}/claim",
            payload={"agent_id": agent_id, "lease_seconds": lease_seconds},
        )

    def complete_task(
        self,
        task_id: str,
        agent_id: str,
        fencing_token: int,
        result: Any,
        *,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Complete a claimed task using its current fencing token."""
        return self._request(
            "POST",
            f"/api/tasks/{quote(task_id, safe='')}/complete",
            payload={
                "agent_id": agent_id,
                "fencing_token": fencing_token,
                "result": result,
                "idempotency_key": idempotency_key,
            },
        )

