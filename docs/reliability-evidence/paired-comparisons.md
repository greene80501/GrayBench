# Explicit development comparisons

`comparison-plan LEFT_SETUP RIGHT_SETUP CACHE PLAN --seed SEED --configuration-comparison TEXT`
freezes two protocols, task families, source, resample count (default 10,000),
confidence level (default 0.95) and a description of configuration differences.
It uses pinned task records and regenerates public requests for each model.
Create the plan before dispatch; file creation does not externally attest that timing.

`compare PLAN LEFT_LEDGER LEFT_RUN RIGHT_LEDGER RIGHT_RUN CACHE OUTPUT` revalidates
task/family identity, protocols, analysis source and both complete ledger reports.
It creates an exclusive output file. Unsupported or incomplete cohorts stay unscored.
Different task sets, repeats, system prompts, extraction, retry policy, evaluation
track, judge, runtime or code identity are rejected. Effective equivalence of model
settings requires separate calibration and is explicitly not certified.

## Auditing the prepared requests

Both paired analysis formats freeze a `request_audit` before dispatch.
For the built-in adapters, the audit reconstructs the expected route,
public user message, declared system prompt, requested controls and
header fields independently of the preparation code. Every prepared
request must match the expected envelope and its frozen digest.
An added message, tool or header invalidates the comparison plan.

The plan records each side's adapter, paths for known envelopes,
requested values and raw output-token fields. On one adapter, it
identifies changed or omitted fields. Unset controls are left to the
provider defaults. Across adapters, the audit shows the original fields
and values for inspection. Token accounting and effective settings
require separate provider evidence.

Registered adapters can participate with their envelopes marked
`unmapped`. Their prepared request digests remain bound. The audit
records their declared settings and public header roster digest.
Both report commands reconstruct the frozen audit before evaluating
scores. Historical plans retain their serialized format.

## Pinned offline rehearsal

The audit replayed on all four 143-task Native and Protected plans.
The Native fixtures used OpenAI Chat and Gemini. Both requested 512
through their respective cap fields, and the audit retained both
field names. The Protected fixtures used two Ollama specifications
and flagged `num_predict` changing from 256 to 512.

The family and binary plans retained the same request audit in each
rehearsal. All eight ledgers verified with zero attempts. Comparison
replay returned `unscored` for each pair. The focused regression passed
138 tests. Two judged comparisons were skipped because they require
the pinned Docker environment.

| Evidence | SHA-256 |
| --- | --- |
| Engine source | `b624f586bec90c819463bd5640d12fccfb543f9fca33e3a78438789712f75703` |
| Native Normal and Hard rehearsal | `c639798cc5a3fb45905da3da4d8f98459883c391ced89670835c7a5932f81f2d` |
| Protected Normal and Hard rehearsal | `c25e5a597064cc1d387ae4b47785a62090d902612f1003c9c90c24b4fd427903` |
| Focused regression JUnit report | `ecf337cff476851a764801aebb6d438ea367f6afcd12082cd9c6cfd138048323` |

## Effect and uncertainty

The estimate is left minus right mean single-attempt success. Whole families are
sampled with replacement using the same indices for both models. Normal/hard
variants and observed repeats remain together. Summed pass differences are divided
by sampled slot totals, preserving task weighting for unequal family sizes.

The exploratory interval uses percentile endpoints with linear interpolation and
a frozen Python 3.12 Random/randrange seed. Python identity and the distribution
digest are recorded. With fewer than two families or no empirical between-family
variation, the report withholds the interval and gives a reason. It does not claim
certainty from a collapsed interval, a p-value, or a universal ranking.

This is **task-family resampling uncertainty conditional on observed generations**.
It assumes exchangeable families; the benchmark is not a probability sample of all
possible tasks. Independent generation variability, bootstrap multiple comparisons,
coverage calibration and alternative interval methods remain required work. Small or unusual
samples can have poor percentile-bootstrap coverage. Reports remain development-only.

The paired-index construction and percentile procedure follow the
[SciPy bootstrap reference](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.bootstrap.html),
which also describes other commonly used interval methods. Stochastic generation
uncertainty is a separate concern; see
[Towards Reproducible LLM Evaluation](https://arxiv.org/abs/2410.03492).

Tests cover a two-family distribution with known support, unequal cluster sizes,
sign reversal, seed/order reproducibility, degenerate intervals, family identity,
incompatible protocols, unsupported cohorts and CLI creation without overwriting.
Synthetic fixture results are not model benchmark scores.

The separate [exact binary study](exact-binary-comparisons.md) supports planned
Holm correction only for single independent paired observations. It cannot be
applied to these clustered bootstrap intervals or repeated/related task records.

Historical validation of the original bootstrap addition:269 tests passed with
Docker enabled, zero failures/errors/skips; lint,
format and credential-value checks pass. An offline plan from the real pinned
datasets contains302 tasks in151 two-variant families. Its digest is
`8bfdde50f033ddf759eed4ce183e03df42d16b0918bfc7261e29f77147ac72c9`.
The plan uses explicitly unverified placeholder models; no API requests or model
results are implied.
