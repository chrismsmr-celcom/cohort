# Automatic Context Continuity — Code Audit

**Branch:** `feat/automatic-context-continuity`  
**Status:** Partial audit; implementation must not begin until the open items below are verified.

## Confirmed from the current branch

### Existing reusable primitives

- `CerbereCohortEvent` is an immutable Pydantic event contract with an event ID, timestamp, agent ID, action, payload and optional metadata. The `event_actor` context manager attributes newly emitted events to the authenticated request actor. Replayed events carrying an event ID are not re-attributed.
- `PersistentWorkspace` owns the SQLite persistence engine. Its schema includes content objects, the event journal, leases, metadata, idempotency records and lease fencing counters. Workspace state is reconstructed by replaying persisted events.
- `TaskCoordinator` is database-backed and owns task lifecycle, task events, lease ownership, fencing tokens and idempotent task creation/completion. It must remain the source of truth for task status.
- `postgres._Connection` adapts the SQL subset used by `PersistentWorkspace` to PostgreSQL. It namespaces persistence tables per tenant schema and serializes transactions on a connection with an advisory transaction lock.
- `api.py` binds an authenticated organization runtime to each hosted HTTP request. The runtime is acquired only after validating the bearer credential or workspace membership. Local mode uses a persistent SQLite workspace.
- The MCP README documents per-agent credentials, organization routing, workspace/task/lease scopes, shared committed state, and the distinction between shared HTTP service and process-bound stdio mode.

### Architectural consequences

1. Context records must be scoped to the authenticated organization/runtime, never to a caller-supplied workspace ID alone.
2. Agent attribution should come from the authenticated request context, not an arbitrary `agent_id` in the submitted body.
3. Task ownership/status should be read from `TaskCoordinator`; context records may reference tasks but must not duplicate their state machine.
4. Context writes should share the persistence transaction boundary with their event/provenance record.
5. SQLite and PostgreSQL support must be implemented together. PostgreSQL table-name translation in `postgres.py` is explicit; a new table is not automatically tenant-namespaced.
6. Context content is untrusted input. It must be bounded and redacted before persistence; a context record must never become policy or trusted system instructions merely because it is stored.

## Open audit items — do not assume these are solved

- MCP currently has a separate `CohortService` facade and a request-principal ContextVar. Its hosted tenant service is created per authenticated organization, while REST uses `tenant_runtime.py` request-bound proxies. Both use PostgreSQL tenant schemas, but their in-memory branch registries are distinct; persisted branch state is the bridge. A new context service must therefore be database-backed and transport-neutral, not attached only to either in-memory registry. Verify the complete MCP service-cache lifecycle and tool scope decorators before wiring it.
- Verify the SDK's public API conventions and packaging before adding methods.
- Verify transaction behavior for the proposed context table on both SQLite and PostgreSQL, including multi-process writes and PostgreSQL tenant schema qualification.
- Verify current API and MCP scope checks at the exact tool/route registration points before adding context read/write scopes.
- Verify test fixtures and existing PostgreSQL integration-test coverage.
- Verify supported lifecycle hooks against current official Claude Code, Codex and Cursor documentation before promising automatic capture.

## First implementation slice now on the branch

- Added `cerbere_cohort.context.ContextStore`, an append-only SQLite/PostgreSQL-compatible record store with revision chains, content hashes, provenance fields, task/session references, 64 KiB content bounds, idempotency checks and read-time expiry enforcement.
- Added explicit PostgreSQL tenant-schema mapping for `context_records`.
- Exposed `context_append`, `context_list` and `context_get` through MCP. Writes derive actor identity from the authenticated MCP principal and derive `source` from the transport; caller-supplied actor identity/source are not accepted.
- Added REST endpoints: `POST /api/context`, `GET /api/context`, and `GET /api/context/{context_id}`. They reuse the existing workspace read/write dependencies and attribute writes to the authenticated user or agent.
- MCP context operations reuse the existing `workspace:read` and `workspace:write` scopes.
- Added SQLite tests for revisions, idempotency, size/limit validation, concurrent revision allocation, and REST actor attribution/read behavior. Python 3.10/3.12 CI passed on an earlier PR revision; the latest commits still need a fresh CI run.

## Remaining before this slice is production-ready

- Wire the same store into the public Python SDK; REST and MCP transport entry points now exist.
- Add secret/sensitive-data filtering before any automatic capture; the current store is not a safe destination for raw prompts or transcripts.
- Add event-journal integration without breaking deterministic workspace replay.
- Add and run PostgreSQL tenant-isolation and concurrency integration tests.
- Validate MCP tool registration and run the full Python/MCP test suites.

## Audit completion gate

This audit is complete only after every open item above is resolved against code or an executable test. Until then, the Todoist audit task remains open.
