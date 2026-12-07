"""Real PostgreSQL integration tests; enabled by COHORT_TEST_DATABASE_URL in CI."""
import os
import threading
from pathlib import Path

import pytest

DATABASE_URL = os.getenv("COHORT_TEST_DATABASE_URL", "").strip()
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="COHORT_TEST_DATABASE_URL is not configured")


@pytest.fixture(scope="module")
def migrated_database():
    import psycopg

    connection = psycopg.connect(DATABASE_URL, autocommit=True)
    connection.execute("CREATE SCHEMA IF NOT EXISTS auth")
    connection.execute("CREATE SCHEMA IF NOT EXISTS storage")
    connection.execute("CREATE TABLE IF NOT EXISTS auth.users (id UUID PRIMARY KEY, email TEXT)")
    connection.execute(
        "CREATE OR REPLACE FUNCTION auth.uid() RETURNS UUID "
        "LANGUAGE SQL STABLE AS $$ SELECT NULL::UUID $$"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS storage.buckets ("
        "id TEXT PRIMARY KEY, name TEXT NOT NULL, public BOOLEAN NOT NULL DEFAULT false, "
        "file_size_limit BIGINT, allowed_mime_types TEXT[])"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS storage.objects ("
        "id UUID PRIMARY KEY DEFAULT gen_random_uuid(), bucket_id TEXT, name TEXT NOT NULL)"
    )
    connection.execute(
        "CREATE OR REPLACE FUNCTION storage.foldername(object_name TEXT) RETURNS TEXT[] "
        "LANGUAGE SQL IMMUTABLE AS $$ SELECT string_to_array(object_name, '/') $$"
    )
    for role in ("anon", "authenticated"):
        connection.execute(
            f"DO $$ BEGIN CREATE ROLE {role} NOLOGIN; "
            f"EXCEPTION WHEN duplicate_object THEN NULL; END $$"
        )
    migrations = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
    for migration in sorted(migrations.glob("*.sql")):
        connection.execute(migration.read_text(encoding="utf-8"))
    yield connection
    connection.close()


def test_all_supabase_migrations_satisfy_api_readiness(migrated_database):
    from cerbere_cohort.api import (
        _REQUIRED_APPLICATION_SCHEMA_COLUMNS,
        _application_schema_ready,
        _onboarding_trigger_ready,
    )
    from cerbere_cohort.postgres import _Connection

    adapter = _Connection(DATABASE_URL, schema="public")
    try:
        assert _application_schema_ready(adapter)
        assert _onboarding_trigger_ready(adapter)
        assert len(_REQUIRED_APPLICATION_SCHEMA_COLUMNS) >= 70
    finally:
        adapter.close()


def test_organization_schemas_are_isolated_and_leases_are_enforced(migrated_database):
    from cerbere_cohort import LeaseError
    from cerbere_cohort.postgres import PostgresPersistentWorkspace

    org_a = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    org_b = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    workspace_a = PostgresPersistentWorkspace(DATABASE_URL, require_leases=True, organization_id=org_a)
    workspace_b = PostgresPersistentWorkspace(DATABASE_URL, require_leases=True, organization_id=org_b)
    try:
        workspace_a.seed({"shared_status": "org-a"})
        workspace_b.seed({"shared_status": "org-b"})
        assert workspace_a.head.data["shared_status"] == "org-a"
        assert workspace_b.head.data["shared_status"] == "org-b"

        with pytest.raises(LeaseError):
            workspace_a.create_branch("agent-a", "unleased-write").set("shared_status", "unleased-write")

        workspace_a.acquire_lease("agent-a", "shared_status", duration_seconds=60)
        branch = workspace_a.create_branch("agent-a", "write-with-lease")
        branch.set("shared_status", "org-a-updated")
        workspace_a.commit("agent-a", branch)

        assert workspace_a.head.data["shared_status"] == "org-a-updated"
        assert workspace_b.head.data["shared_status"] == "org-b"
    finally:
        workspace_a.close()
        workspace_b.close()


def test_shared_connection_serializes_complete_transactions(migrated_database):
    from cerbere_cohort.postgres import _Connection

    connection = _Connection(DATABASE_URL, schema="public")
    transaction_started = threading.Event()
    allow_commit = threading.Event()
    second_started = threading.Event()
    second_finished = threading.Event()

    def transaction():
        connection.execute("BEGIN IMMEDIATE")
        transaction_started.set()
        assert allow_commit.wait(timeout=5)
        connection.commit()

    def concurrent_request():
        assert transaction_started.wait(timeout=5)
        second_started.set()
        connection.execute("SELECT 1")
        second_finished.set()

    first = threading.Thread(target=transaction)
    second = threading.Thread(target=concurrent_request)
    try:
        first.start()
        second.start()
        assert second_started.wait(timeout=5)
        assert not second_finished.wait(timeout=0.1)
        allow_commit.set()
        first.join(timeout=5)
        second.join(timeout=5)
        assert not first.is_alive()
        assert not second.is_alive()
        assert second_finished.is_set()
    finally:
        allow_commit.set()
        first.join(timeout=5)
        second.join(timeout=5)
        connection.close()



def test_context_records_are_isolated_between_organization_schemas(migrated_database):
    import uuid

    from cerbere_cohort.context import ContextStore
    from cerbere_cohort.postgres import PostgresPersistentWorkspace

    org_a = str(uuid.uuid4())
    org_b = str(uuid.uuid4())
    workspace_a = PostgresPersistentWorkspace(DATABASE_URL, organization_id=org_a)
    workspace_b = PostgresPersistentWorkspace(DATABASE_URL, organization_id=org_b)
    context_id = f"shared-project-{uuid.uuid4()}"
    try:
        store_a = ContextStore(workspace_a._conn)
        store_b = ContextStore(workspace_b._conn)

        record_a = store_a.append(
            actor_id="agent-a",
            context_id=context_id,
            context_type="checkpoint",
            content={"owner": "organization-a"},
            source="integration-test",
            idempotency_key="same-key",
        )
        record_b = store_b.append(
            actor_id="agent-a",
            context_id=context_id,
            context_type="checkpoint",
            content={"owner": "organization-b"},
            source="integration-test",
            idempotency_key="same-key",
        )

        assert record_a["revision"] == record_b["revision"] == 1
        assert store_a.latest(context_id)["content"] == {"owner": "organization-a"}
        assert store_b.latest(context_id)["content"] == {"owner": "organization-b"}
        assert store_a.latest(context_id)["record_id"] != store_b.latest(context_id)["record_id"]
    finally:
        workspace_a.close()
        workspace_b.close()


def test_context_revisions_are_serialized_across_postgres_connections(migrated_database):
    import uuid

    from cerbere_cohort.context import ContextStore
    from cerbere_cohort.postgres import PostgresPersistentWorkspace

    organization_id = str(uuid.uuid4())
    workspace_a = PostgresPersistentWorkspace(DATABASE_URL, organization_id=organization_id)
    workspace_b = PostgresPersistentWorkspace(DATABASE_URL, organization_id=organization_id)
    context_id = f"concurrent-context-{uuid.uuid4()}"
    stores = [ContextStore(workspace_a._conn), ContextStore(workspace_b._conn)]
    barrier = threading.Barrier(2)
    results = []
    failures = []

    def append(store, actor_id):
        try:
            barrier.wait(timeout=5)
            results.append(store.append(
                actor_id=actor_id,
                context_id=context_id,
                context_type="checkpoint",
                content={"actor": actor_id},
                source="integration-test",
            ))
        except BaseException as exc:
            failures.append(exc)

    threads = [
        threading.Thread(target=append, args=(stores[0], "agent-a")),
        threading.Thread(target=append, args=(stores[1], "agent-b")),
    ]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)

        assert all(not thread.is_alive() for thread in threads)
        assert failures == []
        assert sorted(record["revision"] for record in results) == [1, 2]
        latest = stores[0].latest(context_id)
        assert latest["revision"] == 2
        assert latest["supersedes_id"] in {record["record_id"] for record in results}
    finally:
        workspace_a.close()
        workspace_b.close()


def test_postgres_context_and_event_journal_commit_and_rollback_together(migrated_database, monkeypatch):
    import uuid

    from cerbere_cohort.context import ContextStore
    from cerbere_cohort.postgres import PostgresPersistentWorkspace

    organization_id = str(uuid.uuid4())
    workspace = PostgresPersistentWorkspace(DATABASE_URL, organization_id=organization_id)
    context_id = f"atomic-checkpoint-{uuid.uuid4()}"
    try:
        record = workspace.append_context(
            actor_id="agent-a",
            context_type="checkpoint",
            content={"next": "agent-b resumes"},
            source="integration-test",
            context_id=context_id,
            task_id="task-atomic",
            idempotency_key="atomic-checkpoint",
        )
        events = [
            event for event in workspace.get_events()
            if event.action == "context.appended"
        ]
        assert len(events) == 1
        assert events[0].payload["record_id"] == record["record_id"]

        def fail_event_persist():
            raise RuntimeError("simulated journal insert failure")

        monkeypatch.setattr(workspace, "_save_new_events", fail_event_persist)
        with pytest.raises(RuntimeError, match="simulated journal insert failure"):
            workspace.append_context(
                actor_id="agent-a",
                context_type="checkpoint",
                content={"next": "must roll back"},
                source="integration-test",
                context_id=f"{context_id}-rollback",
            )
        store = ContextStore(workspace._conn)
        assert store.latest(f"{context_id}-rollback") is None
        assert not any(
            event.action == "context.appended"
            and event.payload.get("context_id") == f"{context_id}-rollback"
            for event in workspace.get_events()
        )
    finally:
        workspace.close()

    reopened = PostgresPersistentWorkspace(DATABASE_URL, organization_id=organization_id)
    try:
        store = ContextStore(reopened._conn)
        assert store.latest(context_id)["content"] == {"next": "agent-b resumes"}
        events = [
            event for event in reopened.get_events()
            if event.action == "context.appended"
            and event.payload.get("context_id") == context_id
        ]
        assert len(events) == 1
    finally:
        reopened.close()
