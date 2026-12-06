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

## Initial implementation decision

Implement one shared context service over the existing tenant database connection. Keep context records separate from the event journal but write a corresponding immutable event in the same transaction. Use append-only revisions with explicit supersession rather than silent overwrites. Start with deterministic filters; defer embeddings and LLM summarization.

## Audit completion gate

This audit is complete only after every open item above is resolved against code or an executable test. Until then, the Todoist audit task remains open.
