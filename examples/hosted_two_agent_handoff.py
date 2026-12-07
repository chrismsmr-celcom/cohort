"""Hosted two-agent Cohort handoff smoke test.

Create two agent credentials in the Cohort dashboard first, named agent-a and agent-b.
Copy each generated Agent ID as well as its one-time token. Grant workspace:read
and workspace:write to both credentials.

Then set COHORT_ORGANIZATION_ID, COHORT_AGENT_A_ID, COHORT_AGENT_A_TOKEN,
COHORT_AGENT_B_ID and COHORT_AGENT_B_TOKEN in the environment and run:
  python examples/hosted_two_agent_handoff.py

The credentials are read from environment variables and are never printed.
"""
from __future__ import annotations

import os
import uuid

from cerbere_cohort import CohortClient


def required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required environment variable: {name}")
    return value


def main() -> None:
    base_url = os.getenv(
        "COHORT_API_URL", "https://cohort-api-hoce.onrender.com"
    ).strip()
    organization_id = required("COHORT_ORGANIZATION_ID")
    agent_a_id = required("COHORT_AGENT_A_ID")
    agent_b_id = required("COHORT_AGENT_B_ID")
    token_a = required("COHORT_AGENT_A_TOKEN")
    token_b = required("COHORT_AGENT_B_TOKEN")

    agent_a = CohortClient(base_url, token_a, organization_id=organization_id)
    agent_b = CohortClient(base_url, token_b, organization_id=organization_id)

    run_id = uuid.uuid4().hex
    task = agent_a.create_task(
        "Hosted two-agent handoff smoke test",
        payload={"run_id": run_id, "acceptance": "agent-b resumes agent-a checkpoint"},
        idempotency_key=f"hosted-handoff-task-{run_id}",
    )
    task_id = task["task_id"]
    project_context_id = f"hosted-handoff-project-{run_id}"
    task_context_id = f"hosted-handoff-checkpoint-{run_id}"
    unrelated_context_id = f"hosted-handoff-unrelated-{run_id}"

    agent_a.append_context(
        "project_fact",
        {"project": "Cohort", "run_id": run_id, "shared_rule": "preserve checkpoint provenance"},
        context_id=project_context_id,
        idempotency_key=f"hosted-handoff-project-{run_id}",
    )
    agent_a.append_context(
        "checkpoint",
        {
            "completed": ["agent-a created the task", "agent-a persisted a checkpoint"],
            "next": ["agent-b verifies the checkpoint and completes the task"],
            "blockers": [],
        },
        context_id=task_context_id,
        task_id=task_id,
        session_id=f"agent-a-session-{run_id}",
        idempotency_key=f"hosted-handoff-checkpoint-{run_id}",
    )
    agent_a.append_context(
        "checkpoint",
        {"must_not_be_shared": True},
        context_id=unrelated_context_id,
        task_id=f"unrelated-task-{run_id}",
        idempotency_key=f"hosted-handoff-unrelated-{run_id}",
    )

    claim = agent_b.claim_task(task_id, agent_b_id, lease_seconds=120)
    if claim.get("status") != "assigned" or claim.get("assigned_agent_id") != agent_b_id:
        raise AssertionError(f"Unexpected task claim result: {claim}")

    bundle = claim.get("resume_bundle") or {}
    records = bundle.get("records") or []
    by_id = {record.get("context_id"): record for record in records}
    expected_ids = {project_context_id, task_context_id}
    if not expected_ids.issubset(by_id):
        raise AssertionError(
            f"Agent B did not receive expected shared/task context. "
            f"Expected {sorted(expected_ids)}, received {sorted(by_id)}"
        )
    if unrelated_context_id in by_id:
        raise AssertionError("Resume bundle leaked context from an unrelated task")

    checkpoint = by_id[task_context_id]
    if checkpoint.get("actor_id") != agent_a_id:
        raise AssertionError(
            f"Checkpoint provenance mismatch: expected {agent_a_id}, got {checkpoint.get('actor_id')}"
        )
    if checkpoint.get("content", {}).get("next") != [
        "agent-b verifies the checkpoint and completes the task"
    ]:
        raise AssertionError("Agent B received an unexpected checkpoint payload")

    completed = agent_b.complete_task(
        task_id,
        agent_b_id,
        claim["fencing_token"],
        {"handoff_verified": True, "source_agent": agent_a_id, "run_id": run_id},
        idempotency_key=f"hosted-handoff-complete-{run_id}",
    )
    if completed.get("status") != "completed":
        raise AssertionError(f"Agent B did not complete the task: {completed}")

    print("PASS: hosted two-agent handoff verified")
    print(f"Task: {task_id}")
    print("Agent A wrote the checkpoint; independent agent B resumed it.")
    print("Shared project context and provenance were preserved.")
    print("Unrelated task context was excluded.")
    print("Agent B completed the task with its fencing token.")


if __name__ == "__main__":
    main()
