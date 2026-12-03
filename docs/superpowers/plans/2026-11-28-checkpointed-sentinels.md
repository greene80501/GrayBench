# Checkpointed reference controls

- [x] Extend the reference-control regression with a bounded run, an interrupted
  control, a reopened ledger, and a resumed run. Assert that completed controls
  are never repeated and that dispatch stays closed until the phase passes.
- [x] Add the opt-in version 3 plan in `campaign_sentinel.py`. Keep the existing
  per-task pass and fail requirements. Record each control with its ordered
  index and the exact run, phase, plan and host evidence. Finalize the phase
  with an ordered receipt manifest. Leave versions 1 and 2 readable.
- [x] Bind the checkpoint rows and final manifest in `ledger_evidence.py` and
  report progress in `ledger.py`. Serialize checkers with a process-released
  SQLite lock next to the ledger. Keep control execution outside the ledger's
  write transaction. If a control is interrupted before commit, rerun that
  same control on resume. Preserve recorded failures.
- [x] Wire `sentinel-plan --checkpointed` and `sentinel-check --max-controls N`
  in `cli.py`. Test both phases with the loopback campaign. Verify a partial
  bundle and a finished bundle, including rejection of inconsistent evidence.
- [x] Verify both 143-task plans and the full control rosters without provider
  calls.
- [ ] Qualify full control execution when the frozen Docker runtime is
  available.
