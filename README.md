# buddie

Verify the claim. Know the context. AI agent reliability toolkit.

buddie checks agent reports against primary evidence with deterministic Core verification, actionable feedback, and permission-controlled local environment diagnostics.

Discovery provides independent evidence triage with the tools actually available when Core is absent, and marks unavailable checks as not checked. Core receipts require an actual Core call. Local MCP and automatic hooks vary by Claude surface; Chat has no local hooks. Cowork and mobile availability require separate live testing. Projects/Context is not shipped.

Install: `pip install buddie==2.1.0`.

[Repository](https://github.com/tsyyan/buddie) | [Privacy](https://github.com/tsyyan/buddie/blob/v2.1.0/PRIVACY.md) | [Release notes](https://github.com/tsyyan/buddie/releases/download/v2.1.0/release-notes.md)

# buddie 2.1.0

2026-12-18

A single release package for four CLI clients, permission-scoped environment evidence, background CI waiting and smaller tool responses.

## Changes

- One compact package for Claude Code, Codex, Gemini CLI and GitHub Copilot CLI; each has its own manifest. Claude Code and Codex have hooks; Gemini CLI and Copilot CLI use MCP and guidance without a gate.
- New env: anchors check the machine observations named in reports under the existing grants and protected policy. The remote server does not observe the caller's machine.
- buddie wait waits for a PR head or commit's CI in the background and returns a ci: anchor, with exit 0 for success, 1 for failure and 3 for undecided.
- verify_report returns concise text by default and the full structured receipt; detail=full restores the detailed text. source_text bounds overlapping grep passages, reports truncation and supports paging.
- Windows Claude Code MCP launch can be configured with the Python command setting. Unreadable repository-search directories are skipped.
- Release packaging prepares a GHCR container image from the same verified wheel and catalog update automation for Cline and Kilo; Kilo generated metadata is regenerated before delivery.
- Structured GitHub feedback forms distinguish verification errors, usability and documentation feedback. Experiment tooling records spend and fixes retry of short HTTP 429 responses.
- receipt-v1 and feedback-v1 add the environment check. The new receipt reader preserves validation of archived 2.0.x receipts against their original check set.

## Upgrade

After publication, install buddie==2.1.0 or update the plugin. The default v0 receipt remains supported; strict receipt-v1 and feedback-v1 consumers must update their schemas and validators. Read the migration and integration guides. Codex users may switch their marketplace to plugin-stable after promotion.

## Permissions

No new runtime dependencies. Environment claims use the existing permission-scoped diagnostics. External evidence checks may fetch cited URLs and GitHub API data; no report collection service.

## Security

The release workflow still requires a verified candidate, immutable file hashes and separate publication authorization. Existing hook and protected-policy limitations remain. Report vulnerabilities through SECURITY.md.

## Limitations

No claim of semantic truth, universal claim detection, or guaranteed interception of visible responses. Smaller tool text is not proof of token or monetary savings; BDX-005 remains an experiment. External catalog display and live authenticated sessions require separate checks.
