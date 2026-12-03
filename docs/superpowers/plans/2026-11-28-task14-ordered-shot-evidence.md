# Task 14 ordered shot evidence plan

**Goal:** Preserve and verify the actual 100 ordered shots produced by the
trusted sampler for protected normal and hard Task 14 judgments.

**Architecture:** Register `qhe14-bell-sampling-request-graph-v2` with the same
public task, reference and private check as v1. Its manifest and staged graph
payload require the versioned shot observation. The trusted worker reads the
return from its own private check; the candidate still returns a circuit and
sampling request. Bind the exact observation in the existing captured terminal
message and ledger chain. Keep v1 and native conditions selectable.

- [x] Exercise the declared recipe, worker, host and ledger boundaries. A pass
  must include exactly one call and a plain list of 100 ordered strings in
  phi-plus support. Invalid and undeclared observation data are infrastructure
  errors. Failed candidates do not receive a sample record. Valid all-identical
  shots remain allowed.
- [x] Stage the bounded observation validator in the judge only. Validate before
  accepting a live terminal verdict and on ledger replay, including reports.
  Preserve malformed observation envelopes as rejected terminal evidence.
- [x] Reproduce the real staged graph worker and pinned Aer on trusted authored
  controls for both suites, including one valid and one rejected request.
  Verify exact observation bytes and retention without resampling. Run focused
  and full regression tests and obtain read-only review.
- [x] Record which scopes passed for publication to the existing draft. Host
  replays leave Docker qualification, external authenticity and independent
  task admission pending.
