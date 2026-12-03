# Paired comparison for native and protected development runs

The original `comparison-plan` and `compare` commands accepted historical
evaluation-recipe setups only. Native and protected ledgers could be summarized
individually but lacked the same frozen paired-family analysis path. The CLI
now selects the setup contract from its protocol track and validates both
setups against the pinned cache before writing a plan. On reporting, it reloads
the setup from each durable run context, checks it against the planned
protocol, verifies its cohort ancestry, and compares verified ledger summaries.
Mixed tracks, suites, populations, exclusions, extraction conditions, native
exception policies, judge identities, and denominators are rejected.

The historical and native tracks bind `JudgeTask` digests and public requests.
The protected track binds both source-task and revised-task digests, then
regenerates each public request from the revised value contract. Task families
are taken from those same bound public records. The existing paired-family
bootstrap and left-minus-right pass fraction are unchanged. A complete pair
is labeled `development_only`, never publication-eligible; either incomplete
or unscorable run yields `unscored` with no comparison value. A one-family
fixture reports the point difference but no confidence interval.

Local HTTPX fixture tests on the pinned Python 3.12/Qiskit Docker image ran
one native and one protected task family through two complete ledgers each:
one accepted answer and one deliberately wrong answer. Both CLI comparisons
returned a left-minus-right fraction of 1, an unavailable interval reason of
`fewer_than_two_families`, and `publication_eligible: false`. Other tests
reject a forged protected source digest, mixed setup kinds, altered stored
context, and output overwrite. These are mechanism checks, not model scores.

The operator's `configuration_comparison` text records an assessment but
does not verify equal effective provider settings or weights. Different
models and provider adapters may have different defaults even when the frozen
request bodies appear comparable. Task admission, independent oracle review,
provider calibration, external authenticity, and clean-machine reproduction
still block release. Normal and hard suites, and native and protected tracks,
must be reported separately. An older archived comparison fixture omits
later `ModelSpec` defaults: its raw canonical plan still hashes to its saved
digest, but parsing it under the current model can add default fields. Its
historical report must not be silently reissued as a current-source score.
The ledger summary now uses the stored run-manifest digest as `protocol_digest`,
reports the current parser's `interpreted_protocol_digest` separately, and
blocks scoring with `protocol_serialization_drift` if they differ. New
dispatches, model observations, delivery completions, and judgments on that
run are rejected; the original engine is needed to continue it. The
`validate-protocol` command makes the same distinction for a standalone JSON
file, with `serialization_stable` showing
whether its parsed representation retains the original canonical identity.
Neither check changes or rewrites archived evidence.

Both GitHub Actions workflows remain manually disabled while the account has
exhausted its included Actions minutes. Local tests are reported separately
from CI.

## Current public prompt audit

The pinned cohort contains 151 public records in each suite. Native
offline plans schedule 143 per suite, leaving eight external-service
tasks per suite out of that population. All 1,812 request preparations
from six built-in adapters preserved the original public prompt on
each of the 302 records.

| Suite | Offline tasks | Protected prompt identical to the pinned prompt | Protected prompt revised |
| --- | ---: | ---: | ---: |
| Normal | 143 | 2 | 141 |
| Hard | 143 | 2 | 141 |

Tasks 0 and 82 keep the original prompt in both suites. The Protected
contracts for the remaining tasks disclose their value, interface or
oracle requirements before generation. A Native-to-Protected score
difference across the full cohort includes the effect of those prompt
changes as well as differences in the judge. Compare models within the
same frozen track, and use an exact-prompt replay to attribute a change
to a checker alone.

From `engine/`, rebuild the request and judge rosters without making
any model requests:

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/audit_public_qhe_profiles.py CACHE AUDIT_DIRECTORY
```

Linux and Windows reproduced both plan rosters. The refreshed unsigned
review packet covers 24 value cards and 262 recipe cards, alongside
16 external-service exclusions. It records 102 unresolved findings across
100 cards, plus missing requirements and independent reviews on all 286
offline cards.
[Current public audit receipt](artifacts/public-qhe-current-audit-2026-12-01.json)

A separate control audit linked 66 new density controls to their six
frozen judges in that inventory. Linux and Windows reproduced the same
report. Independent review remains pending.
[Density control receipt](artifacts/density-dataset-boundaries-2026-12-01.json)
