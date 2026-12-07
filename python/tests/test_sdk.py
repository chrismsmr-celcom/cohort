import json
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError

from cerbere_cohort.sdk import CohortAPIError, CohortClient


class FakeResponse:
    def __init__(self, body):
        self.body = json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body


def test_append_context_sends_auth_idempotency_and_checkpoint_payload():
    client = CohortClient(
        "https://cohort.example/", "agent-token", organization_id="org-1"
    )
    with patch("cerbere_cohort.sdk.urlopen", return_value=FakeResponse({"record_id": "r1"})) as call:
        result = client.append_context(
            "checkpoint", {"next": "run tests"}, context_id="task-1",
            task_id="task-1", idempotency_key="checkpoint-1",
        )

    request = call.call_args.args[0]
    assert request.full_url == "https://cohort.example/api/context"
    assert request.get_header("Authorization") == "Bearer agent-token"
    assert request.get_header("X-organization-id") == "org-1"
    assert request.get_header("Idempotency-key") == "checkpoint-1"
    body = json.loads(request.data)
    assert body["context_type"] == "checkpoint"
    assert body["task_id"] == "task-1"
    assert result["record_id"] == "r1"


def test_claim_task_returns_server_resume_bundle():
    bundle = {"schema_version": "cohort.resume.v1", "records": [{"context_id": "project"}]}
    client = CohortClient("https://cohort.example", "token")
    with patch("cerbere_cohort.sdk.urlopen", return_value=FakeResponse({"resume_bundle": bundle})) as call:
        result = client.claim_task("task/one", "agent-b", lease_seconds=30)

    request = call.call_args.args[0]
    assert request.full_url == "https://cohort.example/api/tasks/task%2Fone/claim"
    assert json.loads(request.data) == {"agent_id": "agent-b", "lease_seconds": 30}
    assert result["resume_bundle"] == bundle


def test_resume_context_encodes_filters_as_query_parameters():
    client = CohortClient("https://cohort.example", "token")
    with patch("cerbere_cohort.sdk.urlopen", return_value=FakeResponse({"records": []})) as call:
        client.resume_context(task_id="task-1", session_id="session-1", limit=10)
    url = call.call_args.args[0].full_url
    assert "task_id=task-1" in url
    assert "session_id=session-1" in url
    assert "limit=10" in url


def test_http_errors_are_exposed_as_typed_api_errors():
    client = CohortClient("https://cohort.example", "token")
    error = HTTPError(
        "https://cohort.example/api/context", 409, "Conflict", {},
        BytesIO(b'{"detail":{"code":"idempotency_key_reused","message":"key reused"}}'),
    )
    with patch("cerbere_cohort.sdk.urlopen", side_effect=error):
        try:
            client.resume_context()
        except CohortAPIError as exc:
            assert exc.status_code == 409
            assert exc.detail["code"] == "idempotency_key_reused"
        else:
            raise AssertionError("Expected CohortAPIError")


def test_complete_task_sends_fencing_token_and_idempotency_key():
    client = CohortClient("https://cohort.example", "agent-token", organization_id="org-1")
    with patch("cerbere_cohort.sdk.urlopen", return_value=FakeResponse({"status": "completed"})) as call:
        result = client.complete_task(
            "task-1", "agent-b", 7, {"verified": True},
            idempotency_key="complete-task-1",
        )

    request = call.call_args.args[0]
    assert request.full_url == "https://cohort.example/api/tasks/task-1/complete"
    assert request.get_header("Authorization") == "Bearer agent-token"
    assert json.loads(request.data) == {
        "agent_id": "agent-b",
        "fencing_token": 7,
        "result": {"verified": True},
        "idempotency_key": "complete-task-1",
    }
    assert result["status"] == "completed"
