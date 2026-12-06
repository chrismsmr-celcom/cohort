from cerbere_cohort import api
from cerbere_cohort.context import ContextStore
from cerbere_cohort.persistence import PersistentWorkspace


def test_rest_context_write_uses_authenticated_actor_and_transport_source(tmp_path, monkeypatch):
    workspace = PersistentWorkspace(tmp_path / "api-context.db")
    monkeypatch.setattr(api, "workspace", workspace)
    body = api.ContextCreateRequest(
        context_type="checkpoint",
        content={"goal": "finish context API"},
        context_id="project-1",
        metadata={"branch": "feature/context"},
    )

    result = api.append_context(
        body,
        context={"principal_type": "agent", "agent_id": "agent-api"},
        idempotency_key="checkpoint-1",
    )

    assert result["actor_id"] == "agent-api"
    assert result["source"] == "rest"
    assert result["revision"] == 1
    workspace.close()


def test_rest_context_read_returns_latest_revision(tmp_path, monkeypatch):
    workspace = PersistentWorkspace(tmp_path / "api-context-read.db")
    monkeypatch.setattr(api, "workspace", workspace)
    store = ContextStore(workspace._conn)
    first = store.append(
        actor_id="agent-a", context_id="shared-project",
        context_type="checkpoint", content={"status": "old"}, source="mcp",
    )
    store.append(
        actor_id="agent-b", context_id="shared-project",
        context_type="checkpoint", content={"status": "new"}, source="mcp",
    )

    result = api.get_context(
        "shared-project",
        context={"principal_type": "user", "user_id": "user-1"},
    )
    assert result["revision"] == 2
    assert result["content"]["status"] == "new"
    assert result["supersedes_id"] == first["record_id"]
    workspace.close()
