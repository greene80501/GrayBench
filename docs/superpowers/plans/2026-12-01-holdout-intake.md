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

## Isolated control qualification

- [x] Test full reference, alternative and wrong-answer coverage, replay of the screened split, and rejection of duplicate assembled controls.
- [x] Freeze the screened split and review target, control inputs, immutable judge image, extraction, resource limits and expected outcomes in a plan that contains only identities and configuration.
- [x] Run the protected bridge without a provider. Preserve the evidence chain and replay each verdict against its frozen program and judge. Require a returned candidate call for every expected pass or failure.
- [x] Verify the complete Normal and Hard workflow in the pinned evaluator, including a failing oracle control and portable evidence replay.

## Admission signatures for the qualified cohort

- [x] Exercise the commands with complete, partial and replaced qualification evidence, and require approvals from two distinct trusted signers.
- [x] Freeze a compact admission target by replaying the screened split and the exact passing control plan and evidence. Bind the evidence file and chain head.
- [x] Require reviewers to assess the control coverage as well as the overlap flags. Verify the target against the private inputs and exact qualification before checking signatures.
- [x] Verify the full target and signature workflow with sandbox controls on Linux and an offline replay on Windows.

## Prospective campaign

- [x] Use the verified admission digest to bind a private cohort, immutable judge configuration and public request roster in a new campaign scope.
- [x] Check the evidence again before dispatch or resume. Reuse the existing generation and judgment ledgers and keep private inputs out of provider requests.
- [x] Verify with a local recording endpoint that a mismatched admission stops before any requests and that a complete run executes and reports both suites.

## Paired comparisons

- [x] Freeze the ordered comparison runs, their creation events and contexts before either records an attempt. Reuse the same admitted cohort, judge, parser and paired request audit.
- [x] Replay the signed cohort and both immutable contexts before scoring. Report Normal and Hard paired effects separately and retain the combined family statistic.
- [x] Verify saved report bytes and reuse the timestamp commitment workflow for the bound runs.
- [x] Test the complete two-model workflow on a recording local endpoint and verify the report from a second host.

## Release evidence

- [x] Use sealed ledger snapshots for both score replay and timestamp verification.
- [x] Recompute the supplied comparison from the private admission evidence. Block incomplete scoring, changed reports and unproven timestamp ordering.
- [x] Produce and verify a compact, optionally signed manifest of exact evidence digests and aggregate results. Keep task text, responses and runtime paths in the controlled archive. Exclude credentials from evidence.
- [x] Verify the archived synthetic pair with its original timestamp on Linux and Windows.
