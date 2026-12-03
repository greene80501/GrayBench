# Protected worker startup recovery implementation plan

> Use superpowers:executing-plans and superpowers:test-driven-development. Steps use checkboxes.

**Goal**

Recover one isolated worker startup failure without rerunning candidate code.

**Design**

[Protected startup recovery](../specs/2026-11-29-protected-startup-recovery-design.md)

**Constraints**

- Freeze `fresh_container_per_case_v3` and one startup recheck. Use separate host and candidate timing and preserve the same case-call bytes.
- Retry only infrastructure startup errors before the host starts the payload writer, after client exit and daemon-verified cleanup.
- Preserve the initial capture on the same case receipt. Reuse remaining candidate time and output budgets.
- Keep v1 and v2 verification and all archived ledgers intact.

## Task 1. Reproduce the startup failure

- [ ] Use the authored worker harness in `engine/tests/test_fresh_protected_cases.py` to inject a pre-ready failure and verify a replacement gets the one candidate payload.
- [ ] Verify the v3 regression fails on v2-only source. Add cases for incomplete cleanup, a second failed launch, a post-handoff failure, and receipt validation.

## Task 2. Implement the host rule

- [ ] Extend `CaseExecution` in `protected_value_contract.py` and use the same timing implementation for v2 and v3.
- [ ] In `protected_value_runner.py`, record exact worker identity, host payload release state, and cleanup evidence. Recheck once on eligible infrastructure failure.
- [ ] Validate the retained first startup capture in `judgment_evidence.py` and ensure the frozen budgets only advance for the final launch. Use the new condition in both suites' fresh-value rows.

## Task 3. Verify and qualify

- [ ] Verify the focused regressions, historical read-only ledgers, fresh Native and Protected planning, and failure injection with the isolated Docker runtime.
- [ ] Review and submit the change under greene80501 without restarting existing generations. Qualify the Protected references on the new frozen source before dispatching model requests.