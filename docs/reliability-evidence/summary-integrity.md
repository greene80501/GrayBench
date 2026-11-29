# Frozen-denominator development reports

This records the summary milestone at 21933ec. The subsequent
[event-to-record verifier](event-row-bindings.md) adds relational bindings and
requires the original engine for legacy logs that lack them.

Ledger summaries now derive their denominator from the frozen task keys and repeat
count. Missing or unexpected sample rows block a score instead of changing the
denominator. Reports include each task's replicate outcomes, counts for every
judgment category, absent/unexpected schedule slots and explicit score blockers.
Unsupported interfaces and infrastructure errors remain distinct from model
failures. Pending generations and judgments remain visible.

The summary checks stored blob hashes, event-chain continuity and foreign-key
relationships before computing a report. All queries run in one SQLite read
snapshot so concurrent generation or judgment cannot mix different database states
inside a single report. This does not authenticate every relational row against
an externally anchored event history or protect against a malicious database owner.

The current engine source digest must match the protocol's frozen analysis digest
to produce `pass_at_1`. A source mismatch still permits diagnostic counts and
provenance inspection, but withholds the score. The setup builder already binds
the entire engine source to this digest; this is deliberately conservative. To
reproduce an older report, use its original source environment. No automatic
migration, changed denominator or revised analysis is silently substituted.

For complete balanced cohorts, the development estimate is the mean single-attempt
success across the frozen task/replicate slots. Repeated samples do not become a
best-of-N score. This report provides no confidence interval or independence claim;
paired model comparisons and task-cluster uncertainty remain separate required work.

Complete reports are labeled `development_only`; incomplete or incompatible
reports are `unscored`. Publication eligibility remains false pending reviewed
task/protocol admission and independent reproducibility. Numeric completeness
does not certify an oracle, effective model configuration or published comparison.

Regression checks cover repeated-sample arithmetic, a missing schedule row, an
unexpected row, distinct unscored outcomes, corrupted evidence, analysis-source
mismatch and a writer committing a judgment during summary generation. The
concurrent report retains the earlier snapshot; the next report sees the commit.

## Native cohort evidence

`scheduled_tasks` counts distinct tasks. `planned_samples` counts all
task and repeat slots. Native summaries include the dataset pin and exact
exclusion reasons from the retained cohort. Creation and ledger replay
check the scope against the stored protocol, including the cohort, runtime,
source, task and scoring policy identities. New offline Native runs
must schedule the exact 143 pinned task keys in order and match the active
dataset pin and source-task digest.

New offline Native runs require the retained cohort. Older ledgers without
it remain readable and report `native_cohort_evidence: missing`, with
`dataset_pin` and `excluded` set to null. A historical offline label can
be inspected with its actual denominator, and a schedule mismatch blocks
its score. For bound records, summary and bundle replay verify the
retained scope offline. Full dataset
verification at campaign planning and execution still requires the pinned
source cache.

Four earlier Native offline ledgers replayed with their original chain
heads and file hashes. In each summary, the recorded dataset pin and all
eight exclusion reasons matched the pinned suite. Exported copies of all
four ledgers replayed with those same scope fields. The verification
report binds each original ledger hash to a replayed bundle manifest.

The refreshed Native plans both reported 143 scheduled tasks, the
pinned dataset and the eight recorded exclusions. The refreshed
Protected plans also reported 143 scheduled tasks per suite. All four
plans retained their prior request paths and bodies and passed ledger
verification. The frozen Docker runtime preflight stopped before any
control execution or model request.

The scope and comparison regression passed 168 tests with 12
Docker-dependent skips. The abandonment and saved-answer regression
passed all 35 tests.

| Evidence | SHA-256 |
| --- | --- |
| Engine source | `e2785da562d8a7e18ccff2fe2f6014d87ea987226b2ee1269c80fa48e6169c28` |
| Four archived Native ledgers and their bundle replays | `e3e0e29a5d141ec155be09c4b9e0474a594edb940fd6d1e92f6c1aabe34141b8` |
| Refreshed Native scope | `631aecd1d6fe2db42d6f7b72cecd3afe5f3e445896824c4d0a1c5b8dbd6c450d` |
| Refreshed Protected scope | `adf01c5c02ab34bf65b3d446292c7a29a268d99dc9bcd8124bee6424c46ceb97` |
| Scope and comparison regression JUnit | `26f3ed1d6244672626383a6a688a06d438f384d3155ec5e1d97ebc47319f4858` |
| Abandonment and saved-answer regression JUnit | `ced08be5479e1cb4c1d181d37326c8e06a07ce017f48aa8a358d056551bb4d09` |

Validation:254 tests pass with Docker checks enabled, zero failures/errors/skips;
Ruff lint/format and the credential-value diff scan pass. No API generations were
used for this change.
