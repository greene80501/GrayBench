# Per-task campaign controls implementation plan

> **For agentic workers:** Use superpowers:executing-plans for the steps below.

A guarded campaign can currently satisfy the reference check with one
passing control even when it schedules 143 tasks. Add an explicit
`sentinel-plan --require-every-task` option for reviews that need controls
for the entire selected cohort.

Keep the existing plan identifier and canonical JSON for saved smoke
checks. The per-task method uses a separate identifier in the frozen plan.
Require one expected pass and one expected failure per task, with distinct
completions within each task. Make plan validation enforce this rule both
at creation and at replay. Verify that both sentinel phases reconstruct
the recorded method and execute the same immutable roster.

- [x] Reproduce the missing per-task check with a regression test.
- [x] Implement the versioned method in `campaign_sentinel.py` and wire it in
  `cli.py` for creation and checking.
- [x] Verify both exact offline plans and the mixed normal and hard loopbacks.
- [x] Document scope and publish the locally verified change.
