# Automatic Context Continuity — Architecture Proposal

**Status:** Core implementation and CI validation complete. Both REST and MCP services are deployed with the merged SDK and atomic checkpoint support. Hosted two-agent verification is the remaining acceptance step.  
**Current branch:** `feat/hosted-two-agent-handoff-example`  
**Product goal:** Make Cohort the persistent shared context layer that lets compatible agents resume work without a human maintaining a root-level Markdown file.

## 1. Product contract

Cohort should maintain a durable, queryable record of the work that agents explicitly make available to the shared workspace:

- project facts and constraints;
- decisions, with author and rationale;
- task ownership, status, progress and blockers;
- session checkpoints and handoff notes;
- active work references (branch, changed files, commit, test status);
- relevant coordination events.

Cohort does **not** magically access private model conversations or hidden client state. An integration must submit events or context through a supported hook, SDK, REST endpoint or MCP tool. The product must show which capture path is active for each client.

The promise is not “every token from every chat is synchronized”. The promise is “the operational context needed to continue shared work is persisted and retrievable, with provenance”.

## 2. Reuse before rebuilding

Existing Cohort primitives to build on:

| Existing primitive | Reuse |
| --- | --- |
| Organization/workspace boundary | Scope all context to the authenticated workspace |
| Agent identity and credentials | Attribute each context write to a real agent |
| Durable task lifecycle and task events | Source of truth for task ownership and status |
| Versioned key-value workspace and branches | Store shared project state and preserve conflict-aware writes |
| Event journal / JSONL history | Record context lifecycle and adapter activity |
| SQLite / PostgreSQL persistence | Keep local and hosted context durable |
| REST, Python SDK and MCP | Expose one consistent context contract; SDK methods are now available in `cerbere_cohort.sdk` |

Do not create a second task system, agent identity system, or competing event journal.

## 3. Context data model

Introduce a first-class context record (exact schema to be validated against existing persistence conventions):

- `context_id`: stable unique identifier;
- `workspace_id`: tenant/workspace scope;
- `kind`: `project_fact`, `decision`, `task_progress`, `session_checkpoint`, `handoff`, or `work_reference`;
- `key`: optional stable key for replaceable facts;
- `content`: bounded structured JSON, not an unrestricted transcript by default;
- `summary`: short human/agent-readable rendering;
- `status`: `active`, `superseded`, or `archived`;
- `agent_id`, `session_id`, `task_id`: provenance and associations;
- `source_event_id`: optional link to the event that produced it;
- `revision`, `supersedes_context_id`: revision lineage;
- `created_at`, `updated_at`, optional `expires_at`.

A record must be attributable and versioned. Conflicting decisions must not silently overwrite one another. Keep history and mark the selected/current decision explicitly.

## 4. Context lifecycle

1. **Bootstrap:** a client identifies its workspace, agent and current task/session.
2. **Retrieve:** Cohort returns a bounded context pack: project facts, active decisions, current task state, latest checkpoint, relevant events and active work references.
3. **Work:** the agent uses existing task, branch, lease and commit primitives.
4. **Capture:** a client adapter or explicit MCP/SDK call submits meaningful events, decisions and progress updates.
5. **Checkpoint:** at task completion, session end, interruption or handoff, the client submits a structured checkpoint.
6. **Resume:** another agent retrieves the latest valid context pack and continues from the recorded state.
7. **Reconcile:** stale or conflicting records are surfaced, not silently treated as truth.

## 5. Context pack contract

The first implementation should be deterministic and bounded. A resume bundle should include:

- workspace/project identity and configured instructions;
- active task, owner, lifecycle state and fencing/lease status where applicable;
- current committed workspace revision;
- latest relevant decisions with provenance;
- latest checkpoint and explicit next steps;
- changed-file / branch / commit references when supplied;
- unresolved blockers and known conflicts;
- capture freshness and omitted/truncated sections.

Do not require embeddings or an LLM to make the first version useful. Add semantic retrieval only after deterministic filtering and relevance tests are reliable.

## 6. Interfaces

Provide consistent operations through REST, Python SDK and MCP:

- `context_get`: fetch a record or bounded context pack;
- `context_search`: filter by workspace, task, agent, session, kind, status and recency;
- `context_put`: create a record or new revision;
- `context_checkpoint`: persist a structured session/task checkpoint;
- `context_handoff`: create a handoff with next steps and work references;
- `context_resume`: build a deterministic resume bundle.

Exact names may follow existing API naming conventions. Every write must be authenticated, scoped and attributed to the request actor.

### Public Python SDK

The synchronous standard-library client is exposed as `CohortClient` from `cerbere_cohort`. It supports explicit checkpoint writes, bounded resume reads, task creation, and task claims that return the server-generated resume bundle.

```python
from cerbere_cohort import CohortClient

client = CohortClient(
    "https://YOUR_COHORT_API",
    api_key="YOUR_AGENT_CREDENTIAL",
    organization_id="YOUR_WORKSPACE_ID",
)

client.append_context(
    "checkpoint",
    {"completed": ["API change"], "next": ["run integration tests"]},
    context_id="release-task",
    task_id="release-task",
    idempotency_key="release-task-checkpoint-001",
)

claim = client.claim_task("release-task", "agent-b")
resume_bundle = claim["resume_bundle"]
```

This is explicit capture. It does not read hidden Claude Code, Codex, Cursor, or other private conversation state.

Both REST and MCP task-claim operations attach the same bounded resume bundle to the claim response. The bundle includes workspace-wide records and records scoped to the claimed task, while excluding records belonging to other tasks. Context writes also append a `context.appended` event in the same database transaction; a failed journal write must roll back the context row.

The cross-agent acceptance test creates two independent MCP service instances with distinct authenticated agent identities against one shared database. Agent A creates a task and writes project/task context; Agent B claims the task and must receive A's checkpoint and provenance in the claim response. This validates service-level handoff, not hidden conversation capture or a production deployment test.

### Hosted two-agent acceptance test

The REST API is deployed at `https://cohort-api-hoce.onrender.com`; the MCP endpoint is `https://cerbere-cohort.onrender.com/mcp`. Both Render services are running the merge commit for PR #118.

Run `examples/hosted_two_agent_handoff.py` with two distinct credentials from the same organization. The script verifies:
- agent A creates a task and writes project-wide plus task-specific context;
- agent B, authenticated with its own credential, claims the task and receives the resume bundle;
- the checkpoint retains `agent-a` provenance;
- unrelated task context is excluded;
- agent B completes the task with its returned fencing token.

The smoke test requires `COHORT_ORGANIZATION_ID`, both generated agent IDs, and both agent tokens. It does not print credentials. The test is not marked complete until it has been run against the hosted API with two active credentials.

## 7. Client capture strategy

Use adapters, not assumptions that all clients expose the same lifecycle API.

- **Claude Code:** investigate native lifecycle hooks and implement a small adapter that sends bounded structured events/checkpoints.
- **Codex:** verify supported hooks/notification mechanisms for the target CLI version before implementation; do not claim native coverage until an integration test proves it.
- **Cursor:** verify available hooks/rules and supported MCP behavior; distinguish automatic lifecycle capture from an MCP tool the agent must call.
- **Generic MCP:** provide a portable bootstrap/checkpoint workflow for any compatible client.

Each adapter must declare its capture capabilities: session start/end, task start/end, tool activity metadata, changed-file references, explicit decisions, checkpoint support. Unsupported signals must be shown as unsupported rather than implied.

## 8. Security and privacy requirements

- Never persist raw prompts, full transcripts, environment values or tool payloads by default.
- Minimize data at the adapter boundary; support configurable allow/deny rules and redaction before persistence.
- Do not store secrets in summaries or context packs; add tests with seeded credentials.
- Enforce workspace membership, agent identity and scopes on every read/write.
- Respect context visibility: private-to-agent, task-shared, or workspace-shared where required.
- Add retention/expiry and deletion behavior before broad hosted rollout.
- Treat agent-generated context as untrusted input. Preserve provenance and do not elevate it to trusted policy.

## 9. Reliability requirements

- Idempotency keys for retryable adapter events and checkpoints.
- Optimistic revision checks; reject stale writes or require explicit reconciliation.
- Atomic persistence of context record + corresponding event.
- Cross-process / cross-instance consistency verified against PostgreSQL.
- Graceful offline behavior: queue locally only if the client adapter can do so safely; otherwise report capture failure clearly.
- Bounded context-pack size with deterministic truncation and explicit freshness metadata.

## 10. Delivery sequence

### Phase A — Contract and audit
Map existing models, persistence, events, API auth and MCP tools. Finalize schema and migration strategy. Identify which current primitives are truly shared across REST and MCP deployments.

### Phase B — Persistent context core
Storage, revisions, provenance, redaction, deterministic resume bundles, SQLite/PostgreSQL tenant isolation, and atomic context-plus-journal persistence are implemented and passed CI #642.

### Phase C — Interfaces and generic MCP
REST, MCP, task-claim resume bundles, and the public Python SDK are implemented. SQLite/PostgreSQL atomicity and the independent-agent service handoff passed CI #642. A hosted two-agent smoke test and runbook are now available; the hosted run itself still requires two active workspace credentials.

### Phase D — Native adapters
Implement one client adapter at a time, starting with the client whose lifecycle hooks are verified and most useful. Validate actual capture rather than documentation-only claims.

### Phase E — Safe continuation
Add handoff, dashboard inspection, redaction, access-control and concurrency protections.

### Phase F — Beta proof
Run a real Claude Code ↔ Codex or equivalent cross-client handoff in a repository. Measure missing context, stale context, manual intervention and capture failures. Update public claims only after the test passes.

## 11. Acceptance criteria for the product promise

Cohort can claim “shared persistent context across agents” only when:

1. Agent A can record project facts, a decision, task progress and a checkpoint.
2. The records survive server restart and are scoped to the correct workspace.
3. Agent B, using a separate identity/client session, can retrieve a bounded resume bundle.
4. Agent B can continue the task without manually reading or updating a shared Markdown file.
5. Concurrent/stale updates are rejected or explicitly reconciled.
6. Secrets and unauthorized workspace data are not exposed.
7. The end-to-end test proves the capture and resume path for each client named in the claim.

Until then, describe the feature as an architecture direction or beta capability, not a completed automatic replacement for all context files.
