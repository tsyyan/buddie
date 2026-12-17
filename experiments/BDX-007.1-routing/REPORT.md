# BDX-007.1 — adaptive routing qualification

Completed: 2026-12-17 UTC. Frozen protocol: a949dfb. Manifest SHA-256:
`ac7a447f66b4459cc8ca0fa9d15618b259c3c99f172ed35db9da6a133cfdc265`.

60 tasks, 40 synthetic controls and 20 controlled public-source examples; source URLs excluded from earlier
planned campaigns. No eligible historical case entered this manifest. 180 unique paired outcomes,
150 reconciled model calls, provider-reported total 2.86601866 RUB. Same model, prompt, receipt and final
literal gate; randomized arm order. Strict reference compares action and exact quotation string.

| Metric | A full | B adaptive | R routing |
|---|---:|---:|---:|
| Strict matches | 54/60 | 56/60 | 58/60 |
| Wrong accepted against strict reference | 2 | 0 | 0 |
| Tokens | 226817 | 35899 | 27169 |
| Cost RUB | 2.08938325 | 0.44980801 | 0.32682740 |
| Sum of per-case arm seconds | 273.87 | 218.61 | 138.28 |
| No model called | 0 | 0 | 30 |

Routing: 20 direct, 20 adaptive, 10 full, 10 hold. Per-stratum strict scores A/B/R:
exact 9/10,10/10,10/10; altered 6/10,8/10,8/10; entity 9/10,8/10,10/10;
multi, conflict and missing each 10/10 in all arms. Routing reduces tokens 88.0% and provider-reported
cost 84.4% against A. Two R errors were conservative holds on repairable public quotations; the two
A wrong acceptances were exact-source boundary/action differences, not fabricated text.
Release gate met: at least A strict count, no new substantive wrong acceptance, lower cost.
This does not establish significance, universal safety, truth or real-world cost savings.

The product RoutingSession replay matched all 60 recorded route decisions and final accepted proposals
using frozen snapshots and recorded responses, without new model calls. This is parity, not a fresh model trial.
The raw campaign artifacts are kept on the research node; only aggregate summary and protocol are included
here. The runner needs the separately configured provider client and prior fixtures; no credentials are included.

Default verifier/hook semantics are unchanged. Routing is local and opt-in.
