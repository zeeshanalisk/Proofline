# Proofline

**An evidence-first workspace and live Irys Blackboard MCP companion.** Proofline makes the evidence, decisions, relationships and unresolved work behind AI-assisted tasks inspectable and reusable.

For the IRYS Presents Prove & Build Olympiad, Proofline focuses on a practical question: can the state behind an AI investigation be inspected, checked and handed off instead of disappearing into a chat transcript?

## What is implemented

### Local evidence workspace

- Typed records: observation, claim, decision, question, gap, calculation and strategy.
- Provenance fields: source title, URL, excerpt/locator and reviewer notes.
- Explicit review status: draft, needs verification, verified, disputed, superseded or open.
- Support/dispute relationships, evidence-coverage metrics and a Markdown handoff brief.
- Local JSON storage; no hosted database or model API required.

### Live Irys Blackboard MCP connection

- Connects to the event-recommended `@iqidis/blackboard-mcp` as a local stdio process.
- Performs MCP initialization and discovers the live tool manifest through `tools/list`.
- Displays each discovered tool's description and JSON input schema.
- Lets the user invoke only tools advertised by the connected server.
- Does not hard-code the advertised tool count or assume one package version's arguments.
- Uses a dedicated Blackboard data directory under `.proofline/irys_blackboard/` by default.
- Requires explicit user consent before starting the external package.

**Version note:** the event page describes a 14-tool server, while the current upstream setup guide documents six tools: `bb_open`, `bb_record`, `bb_links`, `bb_check`, `bb_packet` and `bb_export`. The integration queries the actual running server, rather than claiming both manifests are identical. Always inspect the live schema before invoking a tool.

### Snapshot fallback

- Imports JSON files containing common typed blackboard/state entries.
- Preserves source/provenance fields where available.
- Does not automatically trust an imported `verified` flag; imported claims require human review.
- Exports local Proofline workspace JSON and a readable Markdown report.

## Requirements

- Python 3.10+
- Node.js 18+ and npm/npx for the live Irys MCP connection
- Internet access on first npx connection to download the package if it is not already cached

The snapshot importer and local evidence workspace work without Node.js.

## Quick start (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

## Quick start (macOS/Linux)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Open the local Streamlit URL. Click **Load sample workspace** to explore synthetic sample data.

## Connect the live Irys server

1. Review the upstream project and the security notes in [`SECURITY.md`](SECURITY.md).
2. Install Node.js 18+ and confirm `node --version` and `npx --version` work in the same terminal used to start Streamlit.
3. Open Proofline → **Live Irys MCP**.
4. Read the security notice and tick the consent checkbox.
5. Click **Connect to Irys Blackboard MCP**. Proofline runs the documented package command locally and discovers the actual tools/schema.
6. Select a tool, inspect its input schema, enter the required JSON arguments and invoke it. Use the tool descriptions and required fields shown by the running server; do not rely on copied argument examples from another version.
7. Disconnect when finished. Board data is kept in the ignored `.proofline/irys_blackboard/` folder.

The official event resource documents `npx @iqidis/blackboard-mcp`; Proofline uses `npx -y @iqidis/blackboard-mcp` so the non-interactive Streamlit process can confirm npm's install prompt. Proofline also sets npm's `ignore-scripts=true`, uses isolated npm configuration/cache paths and does not forward API-key environment variables. If the package cannot run with install scripts disabled, do not switch that safeguard off blindly: review the upstream install process and run a locally audited build instead. No API key is required for the Blackboard MCP tools.

## Suggested Irys Stateful Swarms workflow

Use the connected server's live schema to:

1. Open or create a board with `bb_open`.
2. Record at least one sourced observation and one open gap with `bb_record`.
3. Inspect support/dispute relationships with `bb_links`.
4. Run `bb_check` to examine the board's consistency/convergence state.
5. Generate a handoff with `bb_packet` and an interactive export with `bb_export`.

These names describe the current six-tool upstream guide. If the server advertises a different manifest, follow its actual list and schemas instead. Irys repository and project are MIT-licensed. Proofline is a separate MIT-licensed companion; no Irys source files are copied into this repository. Irys marks and project names belong to their respective owners.

## Security and privacy

Read [`SECURITY.md`](SECURITY.md) before connecting or publishing. The Node process runs with your OS user's permissions; Proofline's reduced environment and dedicated data directory are safeguards, not a full sandbox. Use synthetic demo records only. Never commit `.proofline/`, `.blackboard/`, API keys, passwords, tokens, SSH keys or private data.

## Tests

```bash
pip install pytest
pytest -q
```

## License

MIT. See [`LICENSE`](LICENSE).
