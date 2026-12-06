from cerbere_cohort.context import ContextStore
from cerbere_cohort.persistence import PersistentWorkspace
from cerbere_cohort.redaction import REDACTED


def test_context_store_redacts_content_and_metadata_before_persistence(tmp_path):
    workspace = PersistentWorkspace(tmp_path / "context-redaction.db")
    store = ContextStore(workspace._conn)

    record = store.append(
        actor_id="agent-a",
        context_type="checkpoint",
        content={
            "status": "running",
            "api_key": "sk-super-secret-value",
            "note": "Authorization: Bearer abcdefghijklmnop",
        },
        source="test",
        metadata={"password": "p@ssw0rd"},
    )

    assert record["content"]["api_key"] == REDACTED
    assert "abcdefghijklmnop" not in record["content"]["note"]
    assert record["metadata"]["password"] == REDACTED
    assert record["metadata"]["_cohort_security"]["redaction_policy"] == "baseline-v1"
    assert record["metadata"]["_cohort_security"]["redacted_values"] == 4

    stored = workspace._conn.execute(
        "SELECT content_json, metadata_json FROM context_records WHERE record_id = ?",
        (record["record_id"],),
    ).fetchone()
    assert "sk-super-secret-value" not in stored["content_json"]
    assert "p@ssw0rd" not in stored["metadata_json"]
    workspace.close()
