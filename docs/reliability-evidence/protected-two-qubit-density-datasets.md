# Protected two-qubit density datasets

The protected value conditions bind the exact pinned normal and hard
versions of Tasks 137, 138 and 144. Native reproduction runs the original
checks. Normal supplies a function prefix. Hard supplies a standalone task.
Both protected variants declare the same value requirements and retain the
supplied arrays and the trusted measurements.

| Task | Public result | Comparison |
| --- | --- | --- |
| 137 | 1–32 valid two-qubit density matrices | Entanglement of formation at least the supplied threshold in `[0, 1]` bits |
| 138 | 1–32 valid two-qubit density matrices | Quantum mutual information strictly above the supplied threshold in `[0, 2)` bits |
| 144 | Exactly 10 valid two-qubit density matrices | Concurrence zero at the declared resolution |

The state validator checks trace and Hermiticity with absolute tolerance
`1e-12`. It symmetrizes and normalizes trace afterward. An exact rational
positive semidefinite check on the shifted matrix enforces the eigenvalue
floor of `-1e-12`. The trusted metric uses pinned NumPy 2.2.4, clipping
tolerated negative eigenvalues to zero and renormalizing. The concurrence
calculation uses spin-flip overlap singular values. Formation uses binary
entropy of the resulting concurrence expression. Mutual information uses
the joint state and the two reduced-state entropies.
[Qiskit metric definitions](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/quantum_info) ·
[Wootters’ entanglement-of-formation formula](https://arxiv.org/abs/quant-ph/9709029)

The public rule rounds the metric to six decimal places with ties to even
and compares it against the decimal spelling of the supplied threshold.
The judge also checks the rounded values at the ends of a numerical guard
of `2e-7` for formation and concurrence and `1e-10` for mutual
information. If the ends disagree and the other checks leave the verdict
open, the result stays unscored as an infrastructure outcome. A definite
failure still determines the verdict. This guard is a frozen numerical policy
with host calibration. The evidence retains the raw metric, rounded metric
and rounded range. Zero concurrence refers to that resolution.
Judge manifests bind the public contract, the metric module, and the shared
value validation and verdict code.

The [control log](artifacts/two-qubit-density-values-2026-11-28/controls.jsonl)
contains 48 authored cases across the six pinned variants. It includes
single and three-matrix returns, phase and mixed-state alternatives,
invalid matrices, strict equality at one bit, and a mixed state whose
concurrence exceeds one half while its formation falls below it. These
ran through the local value worker and trusted judge. The
[verification record](artifacts/two-qubit-density-values-2026-11-28/verification.json)
also records calibration against Qiskit 2.4.2 using 256 seeded states across
ranks one through four. The largest observed absolute differences were
`2.35e-8` for formation, `1.65e-14` for mutual information and
`2.05e-8` for concurrence.

The regression passed 154 tests with 18 skips. Both production planning
commands selected three tasks and declared the other 148 exclusions in each
suite. Two simulated campaigns recorded and replayed 12 bound judgments
without contacting a model provider.

From `engine/`, run the controls against the pinned isolated runtime with:

```sh
uv run --locked --extra dataset --extra qiskit graybench protected-oracle-review CACHE NEW_REVIEW.jsonl --suite both --task 137 --task 138 --task 144 --image sha256:IMAGE_DIGEST
uv run --locked --extra dataset --extra qiskit graybench oracle-review-inspect NEW_REVIEW.jsonl CACHE
```

The published log uses authored completions and a fixture image identity.
Docker isolation and independent admission remain open.
[Task 137 and 138 upstream diagnostic](task137-138-density-oracle-review.md) ·
[Task 144 upstream diagnostic](task144-concurrence-oracle-review.md)
