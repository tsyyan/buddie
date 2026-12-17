# Adaptive evidence (experimental, local)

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
source text as necessary. This module does not alter current MCP, hook, or
remote-server behavior. It is an opt-in local release candidate, not a
production replacement for verification.

Bounds: 32 claim/source pairs, 2 MiB raw per snapshot, 250,000 visible characters
per source, 600 characters per passage, 3 passages per source. Limits are
explicit, never silently promoted to PASS. Access to the store remains the
caller's responsibility; hashes are integrity checks, not signatures.
