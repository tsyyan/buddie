# Adaptive evidence (2.2, opt-in)

BDX-005.2 used a fixture-specific regular expression. `buddie.adaptive`
replaces that expression with a domain-independent lexical retrieval layer.
It accepts explicit claim IDs, quote strings and cited HTTP(S) URLs from the
caller; it does not search for alternative URLs or infer which entity a claim
refers to. The same snapshot bytes and request give the same projection.

```json
[{"id":"1","quote":"The turbine delivered 29.5 MWh in April.","urls":["https://example.test/record"]}]
```

```sh
python -m buddie.adaptive --store .verbatim --claims claims.json
```

Python: `from buddie.adaptive import project`; call `project(Store(path), claims)`.
The store must already contain the selected snapshots; nothing is fetched.

Each cited source has a row (`candidates`, `no_candidates`, `unavailable`, or
`limit`), a snapshot SHA-256 if known, and up to three candidate passages. The
hash is recomputed before use. Offsets refer to the normalized visible text
layer (not raw HTML or byte offsets). GitHub API bundles are explicitly refused.
The result is advisory, never a receipt or a policy grant. Even an exact
substring is not proof of truth, completeness, freshness, or the absence of
conflicting evidence. The supplied source list is not necessarily complete.

Candidate ranking prefers exact substrings, then lexical overlap without
numbers. This helps expose changed values without encoding a domain-specific
pattern; it also makes different identifiers with similar wording likely
candidates. Do not treat them as equivalent. Language-specific segmentation,
paraphrases, abbreviations, tables, long segments, text decoding, and more than
three competing fragments can limit retrieval. Source bytes can contain
untrusted instructions; the consumer must treat passages as data.

For a final decision, check the revised report against full snapshots with the
existing verifier and apply an independently controlled acceptance policy.
Escalate missing sources, conflicts, low coverage and limits; read additional
source text as necessary. The default verifier, receipts and hook outcomes are unchanged. The new
mode is opt-in and does not replace full verification.

## Integrations

- Local stdio MCP (Claude Code, Codex, Gemini CLI, GitHub Copilot CLI, Desktop,
  or any client): call `verify_report` with `detail: "adaptive"`. The complete
  structured receipt stays unchanged. Additional text is an advisory packet
  selected from the exact digest in each quote finding. Other citations that
  were not selected by the verifier are marked `not_checked`, not silently
  replayed from the cache. Use separate verification requests for them.
- Claude Code and Codex hooks: set `BUDDIE_ADAPTIVE=1` in the environment of the
  client. A rejected quote gets a bounded advisory packet along with the same
  hook reasons and exit code. This uses the same policy-selected snapshot
  store, including ephemeral observed-only stores. No new journal fields or
  interception guarantee. Disabled by default.
- Public HTTP MCP: `detail: "adaptive"` collects fresh public snapshots using
  the existing guarded network and budget, in a temporary request-local
  store that is removed at completion. It does not replay the shared cache;
  `fetch: false` gives gaps if no fresh evidence is available. Remote caller
  cannot select local paths or stores. This is intentionally a different cache
  policy from the default remote verifier.

## Strict local preflight

`python -m buddie.adaptive --strict --store .verbatim --claims claims.json`
returns exit 3 and `decision: hold` if any named source lacks an exact
candidate, a budget is exhausted, a claim has no source, or a required literal
identifier is absent. A claim may specify `required_literals: ["AC-314"]`.
The external caller must fix those strings and the required URL list, not
let the agent rewrite the requirements. `eligible_for_verification` is not
PASS or permission to publish: it only means the conservative preflight
found the exact candidate per specified source. Reverify the full report.
The preflight is local only; it is not automatically enforced by hooks or MCP.

Bounds: 32 claim/source pairs, 2 MiB raw per snapshot, 250,000 visible characters
per source, 600 characters per passage, 3 passages per source. Limits are
explicit, never silently promoted to PASS. Access to the store remains the
caller's responsibility; hashes are integrity checks, not signatures.


## Local Adaptive Routing (2.2, opt-in)

The caller provides the fixed claim ID, quotation, HTTP(S) source list and optional required literal identifiers.
RoutingSession does not fetch, call a model, alter the verifier, or authorize publication. A direct route is
only literal evidence, not a truth or permission verdict. Existing strict preflight remains unchanged.

    python -m buddie.adaptive --route --store .verbatim --claims claims.json

The CLI emits a plan; Python callers retain a session to check the proposal against the same source digests:

    from buddie.adaptive import RoutingSession
    session = RoutingSession(store, claim)
    plan = session.plan
    # Caller handles plan["mode"] and model invocation, if needed.
    result = session.apply({"action": "publish", "quote": claim["quote"]})

Modes:
- direct: unchanged quotation occurs literally in every required snapshot with all required identifiers.
- adaptive: bounded passages available; caller can request a repair proposal from its model.
- full: required identifier differs or projected passages are unavailable; caller receives bounded complete visible text.
- hold: missing, unreadable, integrity-failed or over-budget source; do not call the model for this plan.

For repair, submit {"action":"correct","quote":"..."} to apply; unchanged publish and hold proposals are also
supported. The final gate rereads current selected digests, requires the literal quote in every source and
checks identifier boundaries. Snapshot drift, invalid proposals and unconfirmed evidence hold. The action
label publish means eligible literal proposal, not authorization. A literal fragment can still be misleading
or wrong for the task; require semantic review and an independently controlled publication policy.

Routing is local CLI/Python only; MCP, HTTP and hooks retain their existing opt-in adaptive passage behavior.
Full-route context is untrusted data and may contain private content; do not send it outside the approved
boundary. Routing uses the existing 32 pair/2 MiB raw bounds plus 60,000 UTF-8 bytes visible text per source.
It can conservatively hold on sources outside that bound. The CLI plan alone cannot recheck later proposals.

See [BDX-007.1](../experiments/BDX-007.1-routing/REPORT.md) for controlled qualification; the
candidate-ID CorrectionSession and Command Fit remain experimental, not default enforcement.
