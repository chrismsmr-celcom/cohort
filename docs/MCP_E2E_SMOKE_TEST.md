# Hosted MCP end-to-end smoke test

Run this against a dedicated test workspace and a non-production test credential. The flow validates authenticated identity, task claiming, task fencing, branch isolation, per-key leases, reads, and an atomic commit.

## Preconditions

- Connect an MCP client to the hosted Cohort Streamable HTTP endpoint.
- Confirm the `agent_me` tool is available.
- Use a task created specifically for this test, or resume a known test task. Never create a replacement task when testing recovery of an existing one.
- Keep the returned task fencing token. Do not guess or reuse a token from an earlier claim.

## Test sequence

1. Call `agent_me()`. Record `agent_id`, `organization_id`, `principal_type`, and `scopes`. Do not pass `agent_id` to subsequent tools; the server derives it from the authenticated request.
2. For a new test only, call `task_create(title="MCP E2E smoke test", payload={"purpose":"validate hosted MCP workflow"})`. For a resume test, use the supplied existing `task_id` and skip task creation.
3. Call `task_claim(task_id="...", lease_seconds=600)`. Record the returned `fencing_token`. If the task is already actively leased, do not create another task; inspect `task_get` and wait or resume only after expiry.
4. Call `task_start(task_id="...", fencing_token=<task fencing token>)`.
5. Call `workspace_create_branch(branch_name="mcp-e2e-<unique-suffix>")`. Record the returned branch identifier/name.
6. Choose a unique test key, for example `mcp-e2e-check`. Call `lease_acquire(resource_key="mcp-e2e-check", duration_seconds=120)`. Confirm the lease was granted and record its fencing token.
7. Call `workspace_set_in_branch(branch_name="...", key="mcp-e2e-check", value={"ok":true,"source":"hosted-mcp-e2e"})`.
8. Call `workspace_read_in_branch(branch_name="...", key="mcp-e2e-check")`. Confirm the returned value exactly matches the value written.
9. While the task lease and key lease are still live, call `workspace_commit(branch_name="...", task_id="...", task_fencing_token=<task fencing token>, idempotency_key="mcp-e2e-<unique-suffix>", result={"status":"success"})`.
10. Call `workspace_get_state()` and verify the committed HEAD advanced and the test key is present.
11. Call `task_get(task_id="...")` and verify `status="completed"`, `result.status="success"`, and `error=null`.

## Recovery and failure handling

- **Transport error / timeout:** the server may have processed the request even if the client did not receive its response. Inspect `task_get`, `workspace_get_state`, and the branch read/state before retrying any mutation. Use the same idempotency key for a commit retry.
- **`lease_required`:** acquire the lease for the exact key before calling `workspace_set_in_branch`.
- **Expired task lease:** `task_heartbeat` cannot revive an already expired lease. Re-claim the same task and use the newly returned fencing token. Restart task-bound branch work under that token.
- **`lease_fenced`:** the branch write was stamped with a stale or superseded key-lease token. Acquire a fresh key lease, rewrite the key under that lease, and commit before either lease expires.
- **Long-running client calls:** use a sufficiently long task lease and heartbeat before expiry. Avoid serial retries that consume the lease window.
- **Tool naming:** the lifecycle tool is `task_start`; there is no `task_star` tool.

## Pass criteria

The test passes only when the committed workspace state contains the expected key/value and the same task is `completed` with a successful result. Tool discovery, authentication, or a successful write/read without a successful commit is not an E2E pass.
