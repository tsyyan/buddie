<!-- mcp-name: io.github.tsyyan/buddie -->

# buddie

Verify the claim. Know the context. AI agent reliability toolkit.

buddie checks agent reports against primary evidence with deterministic Core verification, actionable feedback, and permission-controlled local environment diagnostics.

Install: `pip install buddie==2.2.0`.

[Repository](https://github.com/tsyyan/buddie) | [Privacy](https://github.com/tsyyan/buddie/blob/v2.2.0/PRIVACY.md) | [Release notes](https://github.com/tsyyan/buddie/releases/download/v2.2.0/release-notes.md)

# buddie 2.2.0

2026-12-17

Opt-in adaptive evidence for bounded repair context across supported agent integrations, with unchanged verification receipts.

## Changes

- Local MCP verify_report detail=adaptive adds exact-snapshot advisory passages; existing concise and full modes and structured receipts are unchanged.
- Claude Code and Codex hooks may opt in using BUDDIE_ADAPTIVE=1; Gemini CLI, GitHub Copilot CLI and desktop use the MCP option without interception.
- Public HTTP MCP adaptive requests use fresh isolated snapshots under existing network limits; cached private evidence is not replayed.
- Local strict readiness checks every caller-selected source and caller-supplied literal identifiers; a missing or limited source returns hold, not a publication decision.
- Improved ranking of altered short clauses inside long sentences; historical citation replay tracks unavailable and drifted data separately.

## Upgrade

After publication, install buddie==2.2.0 or update the plugin. Existing v0/v1 receipts and default concise output remain supported; opt in to adaptive evidence explicitly.

## Permissions

No new runtime dependencies. The local projector reads only selected existing snapshots, and remote adaptive verification fetches only through the existing guarded network. Hook enrichment uses the same snapshot scope as verification.

## Security

Adaptive evidence is untrusted data and never authorizes publication. Strict preflight is conservative and requires caller-controlled scope. Existing policy and release authorization gates still apply.

## Limitations

Lexical retrieval is bounded and not exhaustive; no guarantee of semantic truth, model compliance, universal source availability, cost savings or interception of already visible answers. Qualification is limited to the tested datasets and runtimes.
