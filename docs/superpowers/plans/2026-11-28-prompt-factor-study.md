# Prompt factor study implementation plan

> Apply the established GrayBench implementation and verification workflow.

**Goal** Measure the separately declared associations of runtime-version disclosure
and code-only output instructions with model answers on development tasks.

**Design** Derive four setups from one frozen current-source protocol. Send the
same concise control instruction in every condition and add either factor or
both. The built-in adapter wire check permits only the declared system text to
differ. Bind the declared runtime versions to a previously fingerprinted image
ID. All four setups keep the exact task prompt, extraction rule, model and judge.
Freeze the setups before dispatch. File-based analysis verifies each run, tracks
every sample and reports exact descriptive contrasts for format rejection and
first-answer success. Incomplete score evidence withholds the contrasts.

- [x] Add failing tests for setup derivation, wire scope, source identity, held-out families and incomplete data.
- [x] Implement the fixed plan, read-only report, command-line verification and focused tests.
- [x] Exercise the planning and report through actual local HTTP and authored fixture judgments.
- [x] Verify adjacent regressions and record focused controls for review findings.
