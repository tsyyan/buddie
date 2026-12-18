# buddie

Verify the claim. Know the context. AI agent reliability toolkit.

buddie checks agent reports against primary evidence with deterministic Core verification, actionable feedback, and permission-controlled local environment diagnostics.

Discovery provides independent evidence triage with the tools actually available when Core is absent, and marks unavailable checks as not checked. Core receipts require an actual Core call. Local MCP and automatic hooks vary by Claude surface; Chat has no local hooks. Cowork and mobile availability require separate live testing. Projects/Context is not shipped.

Install: `pip install buddie==2.2.0`.

[Repository](https://github.com/tsyyan/buddie) | [Privacy](https://github.com/tsyyan/buddie/blob/v2.2.0/PRIVACY.md) | [Release notes](https://github.com/tsyyan/buddie/releases/download/v2.2.0/release-notes.md)

# buddie 2.2.0

2026-12-17

Opt-in adaptive evidence and local evidence routing for bounded repair context, with unchanged verification receipts.

## Changes

- Local MCP verify_report detail=adaptive adds exact-snapshot advisory passages; existing concise and full modes and structured receipts are unchanged.
- Claude Code and Codex hooks may opt in using BUDDIE_ADAPTIVE=1; Gemini CLI, GitHub Copilot CLI and desktop use the MCP option without interception.
- Public HTTP MCP adaptive requests use fresh isolated snapshots under existing network limits; cached private evidence is not replayed.
- Local strict readiness checks every caller-selected source and caller-supplied literal identifiers; a missing or limited source returns hold, not a publication decision.
- Improved ranking of altered short clauses inside long sentences; historical citation replay tracks unavailable and drifted data separately.
- Local Adaptive Routing via CLI and Python selects direct, adaptive, full or hold and checks proposals against all pinned required sources without calling a model.

## Upgrade

After publication, install buddie==2.2.0 or update the plugin. Existing v0/v1 receipts and default concise output remain supported; opt in to adaptive evidence explicitly.

## Permissions

No new runtime dependencies. The local projector reads only selected existing snapshots, and remote adaptive verification fetches only through the existing guarded network. Hook enrichment uses the same snapshot scope as verification.

## Security

Adaptive evidence is untrusted data and never authorizes publication. Strict preflight is conservative and requires caller-controlled scope. Existing policy and release authorization gates still apply. Full-route context can include sensitive source data and must remain inside the caller's approved boundary.

## Limitations

Lexical retrieval is bounded and not exhaustive; no guarantee of semantic truth, model compliance, universal source availability, cost savings or interception of already visible answers. Qualification is limited to the tested datasets and runtimes. BDX-007.1 measured 58/60 strict matches, 88.0% fewer model tokens and 84.4% lower provider-reported cost than full context on 60 controlled single-model tasks; these are not production guarantees.
