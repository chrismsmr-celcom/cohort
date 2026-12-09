# Cohort Connect — product and implementation brief

## Product outcome

A developer should connect two supported agents to the same Cohort workspace and see them coordinate in under five minutes, without manually creating credentials, editing TOML/JSON, or exporting environment variables.

Cohort sells reliable coordination between independent agents—not MCP configuration.

## User journey

1. Sign in to Cohort and select or create a workspace.
2. Open **Connect agents** and choose the agent client.
3. Cohort presents the shortest supported connection path for that client.
4. For OAuth-capable MCP clients, the client opens browser sign-in; the user approves Cohort and selects a workspace.
5. Cohort verifies the client, workspace grant, tool discovery, and first authenticated request.
6. The connected agent appears in the workspace with its client name, identity, permissions, last-seen time, and health state.
7. A second agent can be connected to the same workspace without sharing the first agent's credential.

## Product principles

- OAuth 2.1 is the default for interactive, user-operated MCP clients. Do not ask those users to create or paste long-lived agent credentials.
- Keep per-agent identities, least-privilege authorization, revocation, workspace isolation, and audit events.
- Keep agent credentials for headless/service-to-service clients and clients that do not support OAuth.
- Never claim automatic synchronization when the client only has access to MCP tools. Distinguish tool availability, explicit agent cooperation, lifecycle-hook automation, and background runtime automation.
- Never ask users to edit client config files when the client offers a supported CLI/deep-link setup command.
- Show actionable diagnostics: discovery, authorization, workspace grant, tool listing, first request, and last successful event.
- Never silently fall back to unauthenticated access.

## Scope: first delivery

### A. Make the existing path reliable

- Use the canonical hosted MCP URL: https://mcp.cohort.cerbereag.site/mcp.
- Make OAuth the recommended connection path for Vibe and other OAuth-capable clients.
- Retain static Bearer credentials as an explicit compatibility path only.
- Remove contradictory setup instructions and obsolete Render URLs from user-facing connection docs.
- Test OAuth discovery, dynamic client registration, consent, workspace selection, token refresh, tool listing, and revocation against the production resource URL.

### B. Build a guided Connect experience in the dashboard

- Replace the generic snippet selector with client-specific connection cards.
- For each supported client, show compatibility, exact command or URL, authentication method, and verification step.
- Provide one-click copy and clear status after the user returns from OAuth consent.
- Show connected clients and agent identities; allow revocation and reconnect.
- Keep advanced credentials under an explicit **Advanced / service credentials** section.

### C. Add automatic coordination in stages

- First: publish a workspace-specific coordination profile/instructions that tells agents how to claim tasks, resume context, acquire leases before shared writes, commit with fencing tokens, and checkpoint handoffs.
- Second: add native lifecycle adapters where the client supports them; adapters must be opt-in, privacy-minimized, idempotent, and observable.
- Third: evaluate a small local Cohort companion for clients that cannot be configured remotely. It may detect installed clients, configure supported integrations, and store secrets in the OS credential store.
- Do not build a broad desktop agent until the OAuth and guided-connect path is proven.

## Explicit technical boundary

A browser dashboard cannot silently rewrite local client configuration on a user's computer. True one-click setup across arbitrary local applications requires a local installer/companion or a client-provided deep link/CLI. Until then, use each client's official connection command and be precise about what is automated.

MCP tool access alone does not guarantee that an agent will call task, context, lease, and commit tools. Cohort must ship tested workflow instructions and native hooks where available before marketing coordination as automatic.

## Acceptance criteria

- A fresh Vibe CLI user connects by running one command and completing browser sign-in; no Cohort Agent Credential or environment variable is required.
- No manual config.toml editing is required for the supported CLI flow.
- OAuth grant is scoped to the selected workspace and current user membership.
- Two separately authenticated agents can access the same workspace and retain distinct agent identities.
- Removing a client grant or workspace membership blocks subsequent calls.
- The dashboard distinguishes connected, authorization-required, unavailable, and tool-discovery-failed states.
- A documented two-agent test demonstrates task handoff, context resume, lease/fencing behavior, conflict rejection, and event attribution.
- Any lifecycle capture states exactly which metadata/content is collected and never claims to capture data it does not collect.
