# Security and privacy notes

## What Proofline commits

Proofline is designed so that source code can be published without publishing a user's working data or credentials.

- Local workspace data is stored under `.proofline/` by default.
- The live Blackboard MCP data directory is nested under `.proofline/irys_blackboard/` by default.
- `.env`, `.env.*`, private keys, local workspace data, logs, caches and virtual environments are ignored by Git.
- The application does not ask for GitHub credentials, model API keys, passwords, browser cookies or access tokens.
- The live connector uses a fixed package command, `subprocess` with `shell=False`, a reduced environment allowlist, isolated npm configuration/cache paths, ignored npm lifecycle scripts, a dedicated working directory and local stdio. It does not open a network listener.

## Important limitation

The Irys npm package is external executable code. On first connection, `npx` may download it from the npm registry and run it. The child process runs with the current operating-system user's permissions. A dedicated working directory, reduced environment, isolated npm config/cache and disabled npm lifecycle scripts are useful safeguards, but **they are not an OS sandbox** and do not prevent a malicious or compromised package from accessing files that the operating system allows that user to read.

Only connect after reviewing and trusting the official upstream project and package. For the most cautious workflow, review the source and install/build it locally from the official repository before connecting.

## Data flow

- Manual evidence records and local exports remain on the machine unless the user explicitly shares them.
- MCP tool calls are sent over the local child process's stdin/stdout, not to a Proofline-hosted server.
- The package install step requires access to the npm registry when the package is not already cached. npm uses an isolated clean config/cache; npm lifecycle scripts are disabled by default.
- The package's own behavior is governed by its upstream implementation; Proofline cannot guarantee that third-party code has no telemetry or vulnerabilities.

## Responsible use

Use the included synthetic sample workspace. Do not upload actual student records, private emails, personal identifiers, proprietary files or API keys to a public Irys board or public space.
