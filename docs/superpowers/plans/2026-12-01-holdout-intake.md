# Private holdout intake

## Goal

Implement the dataset separation check in [the reliability plan](../../RELIABILITY_PLAN.md#13-reduce-contamination-and-evaluator-overfitting). It screens a proposed holdout before any generation. Independent authorship, access history, and release approval require evidence from people with those roles.

## Design

- Reuse `JudgeTask` bytes, pair Normal and Hard by family, and bind the private file and its declared authorship evidence to the audit report.
- Always screen all 302 pinned Qiskit HumanEval tasks. Include additional versioned development records when supplied. Compare separate holdout families with each other as well.
- Record exact identity, normalized text, and Python structure overlaps for review. Parse local files without executing canonical answers or tests.
- Write the private report exclusively. Replay it byte for byte with the same inputs and engine from `graybench holdout-screen --check`.

## Implementation

- [x] Test paired tasks, renamed code, additional development records, malformed private inputs, and changed private bytes during replay.
- [x] Add the manifest and comparison in `engine/src/graybench/holdout.py`. Connect it to the command in `engine/src/graybench/cli.py`.
- [x] Document the private input and the limited meaning of a screen without flags. Verify the real command against pinned data on Linux and Windows.

## Signed review

- [x] Test exact split and report binding, review of every flagged pair, and distinct reviewer principals and keys with temporary OpenSSH fixtures.
- [x] Recompute the private screen before making or verifying a review target. Bind its bytes and the split digest in a compact target.
- [x] Reuse detached signature verification with a holdout-specific namespace. Reject self-review, unresolved overlaps, and changed screening or notes bytes.
- [x] Document how to freeze the review target before generation and distinguish signature evidence from independent admission.
