# Protected one-qubit state datasets

The protected conditions cover normal and hard Tasks 136, 142 and 143.
Each binds its exact pinned source and specifies the same public requirements
in both suites. Normal uses a function prefix. Hard uses a standalone prompt.
Candidates produce arrays of numeric values with explicit real and imaginary
components. The trusted judge computes the metric. The native track runs the
original Qiskit HumanEval checks.

| Task | Protected requirement | Upstream defect observed |
| --- | --- | --- |
| 136 | Ten one-qubit density matrices with von Neumann entropy in bits strictly below the supplied epsilon from `1e-12` through `1`. | A fixed matrix with entropy about `0.0051` passes the sole upstream tolerance of `0.01`. |
| 142 | Ten one-qubit density matrices with purity strictly above `1/2`. | A two-qubit density matrix and a maximally mixed one-qubit matrix pass. |
| 143 | Ten pairs of one-qubit statevectors with squared normalized overlap strictly above `9/10`. | A pair of identical two-qubit vectors passes. |

The density checks require a 2-by-2 array, Hermiticity within `1e-12` per
component and real trace within `1e-12` of one. The judge symmetrizes and
normalizes the trace after those checks. The resulting minimum eigenvalue
must be at least `-1e-12`. Metric evaluation clips tolerated negative
eigenvalues to zero and renormalizes. Each statevector has two amplitudes and
a squared norm within `1e-12` of one. Repeated states and alternative
construction methods are allowed.
[Qiskit 2.4 quantum information definitions](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/quantum_info)

State validity, purity and fidelity comparisons use exact rationals from
the decoded numbers. Entropy uses outward-rounded Decimal bounds, starting
at 65 digits and increasing up to 780 when the bounds straddle the threshold.
A comparison that still overlaps the threshold produces an infrastructure
outcome and stays unscored. Judgment evidence retains the submitted arrays,
the metric and comparison margin, or a state validity failure. Entropy
judgments also save both numerical bounds. A rounded display value at the
purity threshold can have a positive exact margin.
[Python Decimal arithmetic](https://docs.python.org/3.12/library/decimal.html)

The later [shared verdict rule](protected-two-qubit-density-datasets.md) lets
a definite failure decide the answer when another check is unresolved. The
one-qubit control log below is bound to the earlier engine source.

The [host control log](artifacts/one-qubit-value-datasets-2026-11-28/controls.jsonl)
contains 42 authored cases across the six source variants. It includes
positive alternatives, incorrect dimensions, invalid state values, the
known tolerance-blind case and exact-threshold equality controls. Task 136
also passes a correct implementation that reuses its return buffer. The
worker serializes each result before invoking the next call. A separate
Qiskit 2.4.2 calculation cross-checked each metric on 80 seeded inputs.
The largest absolute difference was under `1e-15`. A 1,400-digit
reference fell within the reported entropy bounds in all 330 checks.

The regression passed 145 tests with 18 skips. Normal and hard protected
plans each selected the three tasks and declared the other 148 exclusions.
Two simulated campaigns recorded and replayed 12 bound judgments. The
[verification record](artifacts/one-qubit-value-datasets-2026-11-28/verification.json)
binds the source, logs and regression scope.

From `engine/`, run the isolated controls against a pinned image with:

```sh
uv run --locked graybench protected-oracle-review CACHE NEW_REVIEW.jsonl --suite both --task 136 --task 142 --task 143 --image sha256:IMAGE_DIGEST
uv run --locked graybench oracle-review-inspect NEW_REVIEW.jsonl CACHE
```

The host log used authored completions in a local worker subprocess and a
fixture image identity. It covers the new value conditions and carries no
model scores. Docker isolation and independent task admission remain open.
[Task 136 upstream diagnostic](task136-tolerance-oracle-review.md) ·
[Tasks 142 and 143 upstream diagnostic](task142-143-dimension-oracle-review.md)
