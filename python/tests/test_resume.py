from cerbere_cohort.resume import build_resume_bundle


def _record(context_id, revision, created_at, content):
    return {
        "context_id": context_id,
        "revision": revision,
        "context_type": "checkpoint",
        "content": content,
        "source": "mcp",
        "actor_id": "agent-a",
        "task_id": "task-1",
        "session_id": "session-1",
        "metadata": {},
        "created_at": created_at,
        "content_hash": f"hash-{context_id}-{revision}",
    }


def test_resume_bundle_selects_latest_revision_and_orders_newest_first():
    records = [
        _record("project", 1, "2026-12-01T10:00:00+00:00", {"status": "old"}),
        _record("task", 1, "2026-12-02T10:00:00+00:00", {"status": "active"}),
        _record("project", 2, "2026-12-03T10:00:00+00:00", {"status": "current"}),
    ]

    result = build_resume_bundle(records, task_id="task-1")

    assert result["schema_version"] == "cohort.resume.v1"
    assert result["count"] == 2
    assert result["records"][0]["context_id"] == "project"
    assert result["records"][0]["revision"] == 2
    assert result["records"][0]["content"] == {"status": "current"}
    assert result["records"][1]["context_id"] == "task"
    assert result["filters"]["task_id"] == "task-1"
    assert result["freshness"]["is_empty"] is False


def test_resume_bundle_is_bounded_and_reports_omitted_records():
    records = [
        _record(f"context-{index}", 1, f"2026-12-{index + 1:02d}T10:00:00+00:00", {})
        for index in range(4)
    ]

    result = build_resume_bundle(records, limit=2)

    assert result["count"] == 2
    assert result["omitted_count"] == 2


def test_resume_bundle_rejects_invalid_limit():
    import pytest

    with pytest.raises(ValueError, match="between 1 and 50"):
        build_resume_bundle([], limit=0)
