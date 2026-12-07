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
    journal = [event for event in workspace.get_events() if event.action == "context.appended"]
    assert len(journal) == 1
    assert journal[0].payload["record_id"] == result["record_id"]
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



def test_rest_resume_returns_latest_context_revision_for_authenticated_reader(tmp_path, monkeypatch):
    workspace = PersistentWorkspace(tmp_path / "api-context-resume.db")
    monkeypatch.setattr(api, "workspace", workspace)
    store = ContextStore(workspace._conn)
    store.append(
        actor_id="agent-a", context_id="project",
        context_type="project_fact", content={"name": "Cohort"}, source="mcp",
    )
    store.append(
        actor_id="agent-a", context_id="project",
        context_type="project_fact", content={"name": "Cohort", "status": "active"}, source="mcp",
    )
    store.append(
        actor_id="agent-b", context_id="task",
        context_type="checkpoint", content={"next": "write tests"}, source="mcp",
        task_id="task-1",
    )

    result = api.resume_context(
        limit=10,
        task_id="task-1",
        session_id=None,
        context={"principal_type": "user", "user_id": "user-1"},
    )

    assert result["schema_version"] == "cohort.resume.v1"
    assert result["count"] == 2
    project = next(item for item in result["records"] if item["context_id"] == "project")
    assert project["revision"] == 2
    assert project["content"]["status"] == "active"
    workspace.close()


def test_rest_task_claim_includes_shared_and_task_resume_context(tmp_path, monkeypatch):
    from cerbere_cohort.tasks import TaskCoordinator

    workspace = PersistentWorkspace(tmp_path / "api-task-resume.db")
    monkeypatch.setattr(api, "workspace", workspace)
    task = TaskCoordinator(workspace._conn).create("Continue context work", {})
    workspace.append_context(
        actor_id="agent-a", context_id="project",
        context_type="project_fact", content={"repository": "cohort"}, source="rest",
    )
    workspace.append_context(
        actor_id="agent-a", context_id="checkpoint",
        context_type="checkpoint", content={"next": "run two-agent handoff"},
        source="rest", task_id=task["task_id"],
    )
    workspace.append_context(
        actor_id="agent-a", context_id="unrelated",
        context_type="checkpoint", content={"next": "unrelated"},
        source="rest", task_id="another-task",
    )

    result = api.claim_task(
        task["task_id"],
        api.TaskClaimRequest(agent_id="agent-b", lease_seconds=30),
        context={"principal_type": "agent", "agent_id": "agent-b"},
    )

    assert result["status"] == "assigned"
    assert {item["context_id"] for item in result["resume_bundle"]["records"]} == {
        "project", "checkpoint"
    }
    workspace.close()
