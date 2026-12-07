# Cohort adapter for Claude Code

This adapter connects Claude Code's documented lifecycle hooks to Cohort's persistent context API.

## What it captures

- Session start/resume, successful tool-call metadata, turn completion and session end.
- Session ID, event name, model/agent type when supplied, tool name and duration.
- A bounded Cohort resume bundle is printed to Claude's context at `SessionStart`.

It deliberately does **not** read `transcript_path`, persist `tool_input`, persist `tool_response`, or capture prompts. The final assistant message is excluded unless `COHORT_CLAUDE_CAPTURE_LAST_MESSAGE=true` is explicitly set. That opt-in stores at most 4,000 characters and should be used only when the workspace policy permits it.

This is metadata/checkpoint continuity, not complete conversation synchronization. Claude Code hooks expose lifecycle signals; Cohort does not gain access to hidden model state.

## Install

From the Cohort repository root:

```bash
python -m pip install -e ./python
```

Set the following environment variables in the shell that launches Claude Code:

- `COHORT_API_URL`: Cohort REST API base URL, for example `https://cohort-api-hoce.onrender.com`
- `COHORT_AGENT_TOKEN`: a dedicated Cohort agent credential with `workspace:read` and `workspace:write`
- `COHORT_ORGANIZATION_ID`: the workspace UUID
- `COHORT_TASK_ID` (optional): task to scope captured context to

Do not commit credentials or place them in `.claude/settings.json`.

## Enable hooks

Merge the contents of [settings.example.json](settings.example.json) into your project's `.claude/settings.json`. The example uses asynchronous hooks for frequent PostToolUse events so network latency does not block normal tool execution. SessionStart remains synchronous because its resume bundle is injected into Claude's context.

If your environment uses Windows, replace the command with the appropriate Python launcher and absolute script path, for example:

```json
"command": "py \"C:/path/to/cohort/integrations/claude-code/cohort_hook.py\""
```

Restart Claude Code after changing hook settings.

## Privacy and reliability

- The adapter uses a strict metadata allowlist and ignores arbitrary fields from hook payloads.
- It never reads the transcript file.
- Cohort's server-side redaction still applies to submitted content.
- Hook failures are reported to stderr and return exit code 0; they do not block Claude Code.
- PostToolUse and Stop are asynchronous in the sample config. A hook may be terminated by Claude Code at its timeout; failed capture must be treated as a missing event, not as successful synchronization.
- Each event is sent with a deterministic idempotency key.
- Each agent must use its own credential. The API attributes writes to the authenticated credential, not to a caller-supplied actor ID.

## Local smoke test

Feed a fixture to the hook with the environment variables configured:

```bash
echo '{"hook_event_name":"SessionStart","session_id":"local-test","source":"startup","cwd":"/tmp/demo"}' | python integrations/claude-code/cohort_hook.py
```

A successful SessionStart prints the bounded Cohort resume bundle. Other events produce no stdout.
