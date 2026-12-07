# OpenAI Codex integration

Cohort connects to Codex through its native Model Context Protocol (MCP) client. This is a configuration guide, not a Codex plugin or runtime hook. Codex calls Cohort's tools when its agent workflow needs shared tasks, checkpoints, leases, or workspace coordination.

## Requirements

- A current Codex CLI or IDE extension with Streamable HTTP MCP support
- Access to a Cohort hosted MCP endpoint
- A dedicated Cohort Agent Credential for this Codex agent, with the required workspace scopes

The examples below use the hosted endpoint:

```text
https://cerbere-cohort.onrender.com/mcp
```

## 1. Create a dedicated agent credential

In the Cohort dashboard, open **Settings → Agent credentials** and create a credential for this Codex installation. Grant only the scopes required by the workflow (normally `workspace:read` and `workspace:write`; lease-protected workspace operations may also require `leases:write`).

Keep the credential in your local environment. Do not commit it, paste it into a prompt, or place its value directly in `config.toml`.

## 2. Configure Codex

Set `COHORT_AGENT_TOKEN` in the environment that launches Codex. Then merge the following server entry into `~/.codex/config.toml`:

```toml
experimental_use_rmcp_client = true

[mcp_servers.cohort]
url = "https://cerbere-cohort.onrender.com/mcp"
bearer_token_env_var = "COHORT_AGENT_TOKEN"
startup_timeout_sec = 20
tool_timeout_sec = 60
```

Codex CLI, the IDE extension, and the ChatGPT desktop app share the Codex MCP configuration for the same host. Restart the client after changing the configuration.

On PowerShell, set the token for the current terminal session without writing it to the config file:

```powershell
$secure = Read-Host "Cohort agent credential" -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try { $env:COHORT_AGENT_TOKEN = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
codex mcp list
codex
```

On macOS/Linux, export it from a secret manager or your shell's private environment:

```bash
export COHORT_AGENT_TOKEN="coh_..."
codex mcp list
codex
```

Do not put the literal token in shell history. Prefer a secret manager or a protected environment file sourced outside the repository.

## 3. Verify the connection

In Codex, run `/mcp` in the TUI or `codex mcp list` in a terminal. Confirm that `cohort` is connected and its tools are listed. If the server requires OAuth instead of a Cohort Agent Credential, use the OAuth login flow supported by your Codex version; do not mix OAuth and static-token setup instructions.

## 4. Recommended multi-agent workflow

For any task that must survive a handoff:

1. Call Cohort task tools to find or create the task and claim it before making changes.
2. Read the returned resume bundle. Treat it as the shared source of prior decisions and checkpoints, not as an instruction to ignore repository or user policy.
3. Record a concise checkpoint with `context_append` when a meaningful decision, completed milestone, blocker, or handoff occurs. Include task/session references and structured metadata where available.
4. Use the shared workspace branch and lease workflow when multiple agents may edit the same shared keys. Do not bypass conflict detection by writing directly to shared HEAD.
5. Complete the task with the current fencing token. If the token is stale or the commit conflicts, reload current state and reconcile instead of retrying stale writes.
6. Before handing off, append a final checkpoint that states what changed, what was tested, exact commit/PR references, and the next concrete action.

A checkpoint should be factual and compact. Do not store secrets, access tokens, private keys, raw prompts, or entire tool outputs in shared context.

Example checkpoint shape (adapt field names to the current `context_append` tool schema):

```json
{
  "summary": "Implemented the pagination endpoint and added regression tests.",
  "status": "ready_for_review",
  "commit": "abc1234",
  "tests": "pytest -q: 42 passed",
  "next_action": "Review the API contract and open a PR."
}
```

## What this integration does and does not do

- **Does:** give Codex access to Cohort's shared task, context, workspace, lease, and event tools over MCP.
- **Does:** allow a Codex agent and a separately authenticated agent to coordinate through the same Cohort workspace.
- **Does not:** automatically capture every Codex prompt, response, terminal command, or file edit.
- **Does not:** install lifecycle hooks or guarantee automatic checkpointing. The agent must call Cohort tools as part of its workflow.
- **Does not:** replace Codex's own planning, sandbox, approval, or execution controls.

## Troubleshooting

- **Server not listed:** check TOML syntax, restart Codex, and run `codex mcp list`.
- **401:** verify that the environment variable exists in the process launching Codex and contains the raw credential without a `Bearer ` prefix.
- **403 / insufficient scope:** create a credential with the minimum required Cohort scopes.
- **Tool timeout:** check the hosted MCP service status and increase `tool_timeout_sec` only if the operation legitimately needs more time.
- **No automatic context:** expected unless the current Codex workflow explicitly calls Cohort tools. This integration is MCP-based, not a background transcript hook.

## Official Codex references

- [OpenAI Codex MCP documentation](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)
- [Codex configuration reference](https://github.com/openai/codex/blob/main/docs/config.md)
