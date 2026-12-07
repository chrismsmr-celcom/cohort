# Hosted Two-Agent Handoff Verification

This is an end-to-end smoke test for the deployed Cohort REST API. It uses two separately issued credentials in the same workspace and verifies that one agent can resume another agent's task checkpoint.

## Hosted endpoint

- REST API: https://cohort-api-hoce.onrender.com
- MCP: https://cerbere-cohort.onrender.com/mcp

The Python SDK smoke test uses the REST API. It does not send credentials to the MCP endpoint.

## 1. Issue two credentials

Sign in to the Cohort dashboard with a workspace owner or admin account.

1. Open **Settings**.
2. Find the **Agent credentials** section.
3. Create a credential named **agent-a**.
4. Grant **workspace:read** and **workspace:write**.
5. Save the generated **Agent ID** and copy the token. The token is shown only once.
6. Repeat for **agent-b**, with the same two scopes.

The dashboard generates a unique Agent ID for each credential. Use the exact IDs displayed by the dashboard; do not assume they are literally agent-a and agent-b.

Do not paste either token into chat, a source file, a shell command argument, or a repository. The script reads them from environment variables and never prints them.

## 2. Set the environment

You need:
- COHORT_ORGANIZATION_ID: the UUID of the selected workspace. The dashboard stores the selected workspace ID in browser local storage under cohort.active-workspace.
- COHORT_AGENT_A_ID and COHORT_AGENT_B_ID: the exact Agent IDs shown when each credential was created.
- COHORT_AGENT_A_TOKEN and COHORT_AGENT_B_TOKEN: the one-time tokens for those credentials.

### PowerShell

~~~powershell
$env:COHORT_ORGANIZATION_ID = "YOUR-WORKSPACE-UUID"
$env:COHORT_AGENT_A_ID = "AGENT-A-ID-FROM-DASHBOARD"
$env:COHORT_AGENT_B_ID = "AGENT-B-ID-FROM-DASHBOARD"

$secureA = Read-Host "Agent A token" -AsSecureString
$ptrA = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureA)
try { $env:COHORT_AGENT_A_TOKEN = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptrA) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptrA) }

$secureB = Read-Host "Agent B token" -AsSecureString
$ptrB = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureB)
try { $env:COHORT_AGENT_B_TOKEN = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptrB) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptrB) }
~~~

### macOS / Linux

~~~bash
export COHORT_ORGANIZATION_ID="YOUR-WORKSPACE-UUID"
export COHORT_AGENT_A_ID="AGENT-A-ID-FROM-DASHBOARD"
export COHORT_AGENT_B_ID="AGENT-B-ID-FROM-DASHBOARD"
read -rsp "Agent A token: " COHORT_AGENT_A_TOKEN; export COHORT_AGENT_A_TOKEN; echo
read -rsp "Agent B token: " COHORT_AGENT_B_TOKEN; export COHORT_AGENT_B_TOKEN; echo
~~~

## 3. Run the test

From the repository root:

~~~bash
python -m pip install -e ./python
python examples/hosted_two_agent_handoff.py
~~~

The test:
1. Authenticates as agent A and creates a uniquely named task.
2. Writes a workspace-wide project fact, a task checkpoint, and a deliberately unrelated task record.
3. Authenticates separately as agent B and claims the task.
4. Verifies the resume bundle contains the shared fact and task checkpoint, preserves agent A's provenance, and excludes the unrelated task record.
5. Completes the task as agent B using the fencing token returned by the claim.

A successful run prints **PASS: hosted two-agent handoff verified**. If the script fails after claiming the task, its 120-second lease expires automatically.

## Acceptance boundary

A successful run is evidence of a real hosted REST handoff between two separately authenticated agent credentials backed by the deployed PostgreSQL workspace. It does not prove automatic capture of private conversations inside Claude Code, Codex, Cursor, or other agent runtimes. Those clients must explicitly submit checkpoints through the SDK, REST, or MCP.
