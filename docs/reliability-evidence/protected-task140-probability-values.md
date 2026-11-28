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
