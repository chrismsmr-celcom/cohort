import threading
import time

import pytest

from cerbere_cohort.context import ContextError, ContextStore
from cerbere_cohort.persistence import PersistentWorkspace


def test_context_store_appends_revisions_without_overwriting(tmp_path):
    workspace = PersistentWorkspace(tmp_path / "context.db")
    store = ContextStore(workspace._conn)

    first = store.append(
        actor_id="agent-a",
        context_id="project-alpha",
        context_type="checkpoint",
        content={"goal": "Implement API", "open_questions": ["auth"]},
        source="sdk",
        task_id="task-1",
        session_id="session-1",
    )
    second = store.append(
        actor_id="agent-b",
        context_id="project-alpha",
        context_type="checkpoint",
        content={"goal": "Implement API", "open_questions": []},
        source="mcp",
        task_id="task-1",
        session_id="session-2",
    )

    assert first["revision"] == 1
    assert first["supersedes_id"] is None
    assert second["revision"] == 2
    assert second["supersedes_id"] == first["record_id"]
    assert store.latest("project-alpha")["content"]["open_questions"] == []
    assert len(store.list_recent(task_id="task-1")) == 2
    workspace.close()


def test_context_store_idempotency_returns_original_and_rejects_changed_content(tmp_path):
    workspace = PersistentWorkspace(tmp_path / "context-idempotency.db")
    store = ContextStore(workspace._conn)
    first = store.append(
        actor_id="agent-a", context_type="note", content={"x": 1},
        source="sdk", idempotency_key="capture-1",
    )
    retry = store.append(
        actor_id="agent-a", context_type="note", content={"x": 1},
        source="sdk", idempotency_key="capture-1",
    )
    assert retry["record_id"] == first["record_id"]

    with pytest.raises(ContextError) as exc:
        store.append(
            actor_id="agent-a", context_type="note", content={"x": 2},
            source="sdk", idempotency_key="capture-1",
        )
    assert exc.value.code == "idempotency_key_reused"
    workspace.close()


def test_context_store_validates_payload_size_and_query_limit(tmp_path):
    workspace = PersistentWorkspace(tmp_path / "context-validation.db")
    store = ContextStore(workspace._conn)
    with pytest.raises(ContextError) as exc:
        store.append(
            actor_id="agent-a", context_type="note", content={"text": "x" * (65 * 1024)},
            source="sdk",
        )
    assert exc.value.code == "context_too_large"
    with pytest.raises(ContextError):
        store.list_recent(limit=201)
    workspace.close()


def test_context_store_serializes_concurrent_revisions(tmp_path):
    workspace = PersistentWorkspace(tmp_path / "context-race.db")
    second_workspace = PersistentWorkspace(tmp_path / "context-race.db")
    stores = [ContextStore(workspace._conn), ContextStore(second_workspace._conn)]
    barrier = threading.Barrier(2)
    results = []

    def append(store, actor):
        barrier.wait(timeout=5)
        results.append(store.append(
            actor_id=actor, context_id="shared", context_type="checkpoint",
            content={"actor": actor}, source="test",
        ))

    threads = [
        threading.Thread(target=append, args=(stores[0], "agent-a")),
        threading.Thread(target=append, args=(stores[1], "agent-b")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert all(not thread.is_alive() for thread in threads)
    assert sorted(item["revision"] for item in results) == [1, 2]
    workspace.close()
    second_workspace.close()



def test_postgres_context_table_is_qualified_to_tenant_schema():
    from cerbere_cohort.postgres import _Connection

    statement = _Connection._translate(
        "SELECT * FROM context_records WHERE context_id = ?", "org_123"
    )
    assert "org_123.cohort_context_records" in statement
    assert "public.cohort_context_records" not in statement



def test_expired_context_is_not_returned(tmp_path):
    workspace = PersistentWorkspace(tmp_path / "context-expiry.db")
    store = ContextStore(workspace._conn)
    store.append(
        actor_id="agent-a", context_id="temporary", context_type="checkpoint",
        content={"temporary": True}, source="test", expires_at=time.time() - 1,
    )
    assert store.latest("temporary") is None
    assert store.list_recent() == []
    workspace.close()


def test_persistent_context_write_atomically_appends_journal_event(tmp_path):
    database = tmp_path / "context-atomic.db"
    workspace = PersistentWorkspace(database)
    record = workspace.append_context(
        actor_id="agent-a",
        context_type="checkpoint",
        content={"next": "handoff to agent-b"},
        source="sdk",
        context_id="task-atomic",
        task_id="task-atomic",
        idempotency_key="atomic-checkpoint-1",
    )

    events = workspace.get_events()
    assert len([event for event in events if event.action == "context.appended"]) == 1
    event = next(event for event in events if event.action == "context.appended")
    assert event.agent_id == "agent-a"
    assert event.payload["record_id"] == record["record_id"]
    assert event.payload["revision"] == record["revision"]
    workspace.close()

    reopened = PersistentWorkspace(database)
    assert ContextStore(reopened._conn).latest("task-atomic")["record_id"] == record["record_id"]
    replayed = [event for event in reopened.get_events() if event.action == "context.appended"]
    assert len(replayed) == 1
    assert replayed[0].payload["record_id"] == record["record_id"]
    reopened.close()


def test_context_and_journal_roll_back_together_on_persistence_failure(tmp_path, monkeypatch):
    workspace = PersistentWorkspace(tmp_path / "context-atomic-rollback.db")

    def fail_event_persist():
        raise RuntimeError("simulated journal write failure")

    monkeypatch.setattr(workspace, "_save_new_events", fail_event_persist)
    with pytest.raises(RuntimeError, match="simulated journal write failure"):
        workspace.append_context(
            actor_id="agent-a",
            context_type="checkpoint",
            content={"next": "must not persist alone"},
            source="sdk",
            context_id="rollback-checkpoint",
        )

    # The transaction rolled back both the context row and any journal entry.
    assert ContextStore(workspace._conn).latest("rollback-checkpoint") is None
    assert not any(event.action == "context.appended" for event in workspace.get_events())
    workspace.close()
