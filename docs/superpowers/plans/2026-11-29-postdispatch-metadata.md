# Post-generation metadata recheck implementation plan

> Use superpowers:executing-plans and superpowers:test-driven-development. Steps use checkboxes.

**Goal**

Preserve valid answers across one transient provider metadata gateway error when the same identity can still be verified in the frozen window.

**Design**

[Post-generation metadata recovery](../specs/2026-11-29-postdispatch-metadata-design.md)

**Constraints**

- Python 3.12 and protocol 3.3. Add the optional `postdispatch_metadata_policy` value `read_only_gateway_recheck_v1` and omit it when absent.
- Reuse the exact existing captured GET eligibility rules for 502, 503, and 504. Allow one extra GET for a returned attempt with the live token and time remaining. Preserve the first response before sending the second GET.
- Use existing post-observation binding, identity, and timing checks. Never resend model generation. Existing plan digests and ledger replay have to survive unchanged.
- Account for failed, interrupted, nonmatching, and late rechecks in tests. Use local fixtures, with no provider keys or billable traffic.

## Task 1. Prove the observed failure and the recovery contract

- [x] Extend `engine/tests/test_predispatch_metadata_recheck.py` with a policy-enabled 503/200 post-check regression. Require one generation POST, two post GETs, a persisted first receipt before the second GET, and a stable verified ledger.
- [x] Run that test on the existing engine and confirm it fails because the post-check recovery policy is unavailable.
- [x] Add cases for a second 503, observed model drift, 401, late response, and interruption after persisting the first response. Preserve the existing terminal behavior fixture for the historical policy.

## Task 2. Bind the new policy and the first failure

- [x] Update protocol validation in `contracts.py` and pairing in `comparison.py`. Freeze one policy value in the Normal and Hard planning paths in `native_campaign.py`, `protected_campaign.py`, and `campaign_setup.py`.
- [x] Add the append-only `post_metadata_gateway_failures(attempt_id,content,recorded_at)` ledger table and matching `post_metadata_gateway_failure` event. Reuse the live post-observation claim check and verify the failed GET capture at append time and during ledger replay. A first failure must follow a returned delivery and precede the final observation and its timing check.
- [x] Handle historical read-only ledgers without schema writes. Include the new policy in pair compatibility checks and the attempt-bound failure in reporting.

## Task 3. Issue and verify exactly one extra read

- [x] In `model_discovery.py`, record the first eligible failure with the existing post token before issuing one more metadata GET. Bind the final observation through the existing ledger path.
- [x] Run the specific regressions plus attempt binding, evidence integrity, compatibility, and report tests, with an archived read-only ledger. Check the source and request digests for the new plans and verify no active run changes.
- [x] Review the diff and document the recovery and its limits.
- [ ] Submit under greene80501 with [skip ci] after verification.
