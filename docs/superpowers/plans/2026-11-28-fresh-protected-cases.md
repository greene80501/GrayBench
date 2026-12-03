# Fresh containers for protected value cases

Add a frozen development condition that gives each protected value call
to a fresh container. Use the existing public code extraction, JSON worker,
host-side oracles and image security options. Validate the ordered case
roster before starting any case. The host sends the current call only and
keeps the expected outputs and the rest of the case roster.

Freeze an aggregate timeout and output limit. Stop at the first execution
failure and retain a verified prefix of receipts. A startup timeout is
an infrastructure outcome. A timeout after worker startup is a candidate
timeout. The plan and receipts include a distinct execution policy.
Separate the two policies in provenance and comparisons. The shared-worker
condition remains available for historical and development comparisons.

- [x] Add red tests for independent case state, payload scope, bounded
  capture, image preflight, freeze/resume, and receipt binding.
- [x] Implement the fresh execution policy in protected planning, controls,
  judgment and ledger verification. Check the exact local image before
  protected campaign operations that would dispatch or claim work.
- [x] Run production control paths with authored local process fixtures,
  and verify receipt and frozen setup replay. Record limitations while the
  Docker engine is unavailable.
