# Proofline architecture

## Design principle

Keep durable work product separate from the transient chat transcript. A record is a typed assertion with provenance, review state, confidence note and explicit support/dispute links.

## Two integration modes

### 1. Live Irys Blackboard MCP (primary)

Proofline starts the event-recommended `@iqidis/blackboard-mcp` as a local stdio process only after the user checks an explicit consent box. The client performs the MCP initialize handshake, calls `tools/list`, displays live descriptions and JSON Schemas, and invokes only tools advertised by that connected server.

This deliberately avoids hard-coding the tool count or the input shape. The event's page describes 14 tools, while the current upstream SETUP guide documents exactly six tools (`bb_open`, `bb_record`, `bb_links`, `bb_check`, `bb_packet`, `bb_export`). Runtime discovery avoids silently relying on either list. Package versions and upstream source can drift; inspect the live tool manifest.

The upstream server's board storage is pointed at `.proofline/irys_blackboard/` by `BLACKBOARD_PROJECT_DIR`. Proofline does not reimplement Irys state management. It provides a review surface and dynamic MCP client around the upstream tools.

### 2. Snapshot import/export (fallback)

When no local Node/MCP environment is available, a user can import a JSON blackboard/state snapshot. The adapter maps common typed entries into Proofline records. Imported records are marked for human review; an upstream `verified` flag is not automatically trusted. This is a fallback interoperability path, not a claim of live integration.

## Local data model

Each Proofline record contains:

- `id`: stable record identifier.
- `kind`: observation, claim, decision, question, gap, calculation or strategy.
- `title` and `content`: concise assertion and details.
- `source_title`, `source_url`, `source_excerpt`: provenance and locator.
- `confidence`: reviewer-entered estimate, not calibrated probability.
- `status`: draft, needs_verification, verified, disputed, superseded or open.
- `supports` and `disputes`: record IDs connecting evidence.
- `notes`, `origin`, `created_at`, `updated_at`: audit and handoff metadata.

## Security boundaries

- The MCP server is a separate Node process running locally; its tools are discovered from the live manifest.
- Proofline passes a minimal environment allowlist and does not forward API-key variables.
- The process uses a dedicated working/data directory, and no listening network socket is opened by Proofline.
- This is not an OS sandbox. The process runs with the user's OS permissions; users must review/trust the upstream package before running it.
- Do not use sensitive or confidential material in a public demo.
- The app does not automatically certify evidence or call an LLM.
