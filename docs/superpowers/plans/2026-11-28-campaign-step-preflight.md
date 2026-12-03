# Campaign preflight for every dispatch command

- [x] Exercise each CLI step command with Docker unavailable. Assert
  that it writes no ledger events and creates no provider transport.
- [x] Use the campaign driver's runtime gates for single-step commands and
  preserve their step results. Keep stop reasons specific to the
  missing engine, local endpoint or frozen image.
- [x] Keep one local Docker binding for an entire campaign invocation.
  Use it for image checks and judge work even if the selected context
  changes during a run.
- [x] Verify provider-free blocking on the actual host, simulated Docker
  readiness, healthy fixture runs, saved answers and reference checks.
