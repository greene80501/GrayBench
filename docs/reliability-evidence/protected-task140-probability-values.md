# Protected probability values for Task 140

The original Task 140 checks accept 16 entries of `0.1` as a probability
vector. The mass is 1.6. They also use a non-strict entropy test despite the
public wording. The original tests remain pinned for native reproduction.
[Exact-test evidence](task140-probability-oracle-review.md)

The separate `task140-probability-entropy-values-v1` oracle accepts a finite
threshold in `[0, 4)` bits. The return value must contain exactly ten
vectors, each a 16-entry array of finite numbers in `[0, 1]`. The value
worker serializes Python lists and tuples to the same arrays. The oracle checks
each vector's mass against one with absolute tolerance `1e-12`. A vector within
tolerance is divided by its mass before calculating base-2 Shannon entropy
with `math.fsum`. Each result must be strictly greater than the input
threshold. Zero entries contribute zero. Repeated vectors and any
construction method are allowed. A uniform vector has entropy four and
therefore qualifies for every input in the declared domain.
[Shannon entropy definition](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.entropy.html)

The normal prompt uses a function prefix. The hard prompt supplies the same
contract as a standalone task. The protected campaign freezes six calls in
the same order for both suites. The judge manifest binds their identifiers,
the source and revised task identities, and the contract and oracle source
files. On parsed returns, judgments retain each original vector, its mass,
the entropy when mass is valid, and its verdict.

The [host control log](artifacts/task140-probability-values-2026-11-28/controls.jsonl)
records eleven predeclared authored cases per suite. Both suites accepted
uniform, nonuniform and adaptive-support constructions, including tuple
returns. Both rejected the
1.6-mass vector, exact-threshold entropy and zero entropy. Negative,
boolean, nonfinite and short outputs failed value parsing. The witness
solutions ran through the value worker subprocess and trusted oracle on
Windows. Its image identity is a test fixture. A separate Decimal calculation
checked the 840 saved vectors, including 120 mass failures and 40 strict
equality rejections. The largest entropy difference on valid-mass vectors
was about `4.56e-17` bits.

Both simulated campaigns stored one passing and one failing judgment and
replayed all four from exported ledgers. Both production planning and
creation commands completed offline with 150 other tasks explicitly excluded
per suite. The regression passed 132 tests with 18 skips. The
[verification record](artifacts/task140-probability-values-2026-11-28/verification.json)
binds the raw log, regression and campaign evidence.

Use the normal production control command when the pinned Linux image is
available. Both commands run from `engine/`.

```sh
uv run --locked graybench protected-oracle-review CACHE NEW_REVIEW.jsonl --suite both --task 140 --image sha256:IMAGE_DIGEST
uv run --locked graybench oracle-review-inspect NEW_REVIEW.jsonl CACHE
```

The shared semantic judge has a new source digest. Earlier reports keep their
original provenance. Docker isolation and independent task admission are
pending. The host control outcomes describe authored fixtures and carry no
model score.

## Exact mass and bounded entropy in v2

Both default Protected plans select
`task140-probability-entropy-values-v2`. It uses the same six thresholds.
For each vector, it compares the exact mass of the decoded numbers with
the stated tolerance and normalizes by that mass. Reciprocal power-of-two
probabilities give exact entropy. Other results use outward Decimal
bounds at 65, 130 and 260 digits. A decisive bound determines the strict
comparison. An unresolved comparison gets an infrastructure outcome
when no other check establishes a definite failure.

The pinned sandbox replay used identical candidate bytes and call rosters
for the four boundary witnesses. At one bit, adding a probability of
`2**-60` to the two half-probabilities yields normalized entropy about
`5.24e-17` bits above the threshold. The v1 calculation rounded to one
and failed the answer. The v2 lower bound exceeded one and passed.
A second witness with exact mass error about `9.99992e-13` also passed
v2 after v1 rounded the mass error beyond the tolerance. Both versions
rejected the adjacent out-of-tolerance mass and exact 3.5-bit equality.

From `engine/`, use fresh output paths for the paired qualification.
Pass `verify` in place of `run` to replay the resulting log offline.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/qualify_task140_entropy_v2.py \
  run v1 CACHE V1_CONTROL_LOG.jsonl
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/qualify_task140_entropy_v2.py \
  run v2 CACHE V2_CONTROL_LOG.jsonl
```

The earlier development results retain their v1 identities. The new
unsigned review records cover six public requirement links across the
two cards. Independent review remains open.
[Task 140 requirement map](task140-entropy-v2-requirements.json) ·
[v2 verification receipt](artifacts/task140-entropy-v2-2026-12-01.json)
