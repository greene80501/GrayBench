# Resumable Batch Generation Implementation Plan

> **Execution:** Use superpowers:executing-plans and superpowers:test-driven-development for the implementation. The frozen synchronous studies continue on their original checkout.

**Goal** Run the same public task through supported asynchronous model APIs, reconnect to accepted jobs after a restart, and grade each verified result once.

**Architecture** Add an explicit batch generation condition to new protocols. Freeze the item roster and bind one durable submission to a provider job, its terminal artifact, and the existing per-sample generation and judgment records. Reuse the existing adapters for public request preparation and response parsing, the existing judges and controls for scoring, and the existing ledger event chain and sealed bundle for replay.

**Stack** Python 3.12, SQLite, HTTPX, Pydantic, pytest, existing pinned Qiskit and Docker runtimes.

**Contract** [Generation and scoring contract](#generation-and-scoring-contract).

## Generation and scoring contract

- A separate protocol schema identifies the batch mode, provider batch route, observation policy, effective settings evidence, and artifact limits. Older protocols retain their exact serialization, fingerprints, observations, and report results. OpenAI and Gemini can be compared within a prespecified batch condition when underlying public prompts, population, replicas, judging, stopping rules, and eligibility agree. Provider account and service tier remain explicit. Provider defaults remain reported as defaults, and batch queue time stays outside model latency.
- Each plan contains a deterministic roster mapping opaque item keys to frozen task, replicate, and prepared-request digest. Shards, byte limits, and assignment are fixed before any submission. Request construction reads public tasks only. The first eligible matched Protected Hard study contains 143 tasks and three replicas per provider, with separately declared exclusions. The transport probe is outside the study.
- The ledger commits a unique submit intent before the create request, even across simultaneous processes. An interrupted create without a verified receipt stays ambiguous. Recovery may adopt a unique, provider-confirmed ID with an exact matching submission binding. Status polling and result downloads use only the accepted ID, with bounded read-only retries. A recovered process cannot create a second job for an existing intent. Files uploaded for OpenAI are verified before the generation create and each step has distinct evidence.
- Job-level evidence contains raw content, safe headers, bounded receipt times, exact request and artifact hashes, and model metadata around submission and result receipt. It records provider clocks and returned item model labels separately. It does not supply fabricated item dispatch events, per-item latency, or time-bounded synchronous model observations. Source, adapter, parser, runtime, provider credential scope label, job ID, and item key all bind the imported answer.
- Import first validates response structure, job and roster identity, model identity, and the union of returned and rejected keys. Correlate by key instead of line position. A refused or empty model response remains a returned answer. Missing, extra, duplicate, malformed, or errored items preserve raw evidence and block a complete paired score. Idempotent reimport verifies the same artifact and cannot replace a result. Retain the existing before and after grading controls. Qualification requires both original condition verification and offline artifact replay.
- The Gemini probe returned a matching row and passed the pinned Native Normal task. OpenAI documents Chat Completions Batch support for the pinned model, but the dedicated synchronous credential's probe was rejected at file upload for missing Files write permission. The probe made no batch creation request. That credential stays in use for the ongoing sync studies. A separately scoped batch credential and a successful one-item OpenAI pilot are prerequisites for a paid paired batch study. [Gemini Batch documentation](https://aistudio.google.com/docs/batch-api) · [OpenAI Batch documentation](https://developers.openai.com/api/docs/guides/batch)
- OpenAI lists the pinned GPT-4o mini snapshot for shutdown on January 14, 2027. A newly chosen model requires a new prespecified pair with its exact model identities. [OpenAI deprecations](https://developers.openai.com/api/docs/deprecations)

## Implementation checks

| Risk | Required behavior |
|---|---|
| Process dies after create leaves the client | Preserve intent and ambiguity. Restart performs zero creates. An exact uniquely attributable receipt can be adopted. |
| Job returns out of order or output and error files overlap | Verify a strict single item-key mapping. Conflicts and gaps withhold comparison eligibility. |
| Crash during import or immediately after a commit | Roll back together or resume idempotently with identical row hashes. A second artifact cannot replace a returned result. |
| Provider metadata changes during a queued job | Preserve both observations and use the existing unresolved-model policy. Never infer stability from a job ID alone. |
| Replay reads old synchronous ledgers or a different batch job | Historical fingerprints stay identical. Unmatched job and roster bindings fail replay. |

### 1. Freeze the batch condition and exact public roster

- [x] Add tests in `engine/tests/test_batch_plan.py` for 429 stable item keys, deterministic byte-bounded shard placement, repeated public request bodies with unique keys, and changed bodies or batch limits affecting the frozen identity.
- [x] Define the batch condition in `engine/src/graybench/contracts.py`. Add `build_batch_roster(protocol, requests, *, run_id)`, `batch_payload` and the typed artifacts in `engine/src/graybench/batch_plan.py`. Validate exact task keys and prepared requests using existing contract digests.
- [x] Bind two identical sample groups to a distinct `BatchComparisonPlan` in `engine/src/graybench/batch_comparison.py`. Reuse `comparison.py` and its public request audit, and keep the historical reader limited to synchronous plans.
- [x] Verify the new plan tests and the existing protocol, request comparison, and bundle replay tests. The focused Windows run passed 57 tests with four skips. Offline replay of the two frozen Protected Hard rosters reproduced all 858 request bodies and identical groups of 250 and 179 per model.

### 2. Record job state and implement provider request and result codecs

- [x] Register exact batch inputs in the ledger. Commit a unique creation claim before returning the create request. Bind a direct acknowledgment or exact recovery response to its roster, and replay its raw bytes and event order from the sealed bundle. Exercise concurrent claims, unknown delivery, recovery in a fresh interpreter, and altered records.
- [x] Poll the accepted job with the frozen model and byte limit, committing the raw receipt and replayable status in the ledger. Keep transient GET failures and choose a terminal receipt only when concurrent observations agree on the results.
- [x] Bind terminal result files and their per-item records to the saved receipt. Reconcile the exact key roster in `engine/src/graybench/batch_results.py`, preserving incomplete and contradictory results so the report can withhold a paired score.
- [x] Send the frozen Gemini inline request once through the existing authenticated transport. Persist the full bounded capture and admit only a matching provider job. Test committed intent before dispatch, timeout, malformed and conflicting receipts, response size limits, credential redaction, and GET-only polling after reopening.
- [x] Submit OpenAI Chat Batch through the same creation journal after the exact uploaded input is read back. Record upload and download evidence separately. Test restart after a transient read, out-of-order output, and withholding when upload or readback is uncertain or conflicting.
- [x] Recover an unconfirmed creation with an authenticated GET using an independently identified job ID. Keep unsuccessful reads and conflicting job identities in the ledger and verify their order and bindings during offline replay.
- [x] Test unknown creation responses, terminal failures, partial completion, missing and duplicate item IDs, receipt size caps, exact public request payloads, and raw provider response provenance.
- [x] Require authenticated model metadata before shard creation and bind an after read to the verified terminal receipt. Retain unavailable and changed metadata in the ledger, block the score when metadata cannot be matched, and reproduce the result offline.

### 3. Import verified results and reuse grading and report gates

- [x] Admit the complete roster of verified generations in one ledger transaction. Preserve the terminal receipts, provider row digests and item identities. Verify identical resume, rollback, and rejection of incomplete or conflicting provider results.
- [x] Run admitted generations through the frozen judges from `evaluation_campaign.py` using `engine/src/graybench/batch_campaign.py`. Pinned Docker controls for both suites and both tracks produce one pass and one fail each and replay from a sealed bundle without provider access.
- [x] Freeze the existing judge-control plan and host contract into batch registration. Checkpoint each before and after control, guard dispatch and grading, require the complete judgment roster, and derive a development score from the live ledger or the sealed archive. Exercise failed controls and a restart during verification.
- [x] Expose registration, controls, submit, recovery, result retrieval, grading and reporting through the CLI. Exercise complete and incomplete runs over loopback HTTP with real Docker and replay their bundles without provider access.
- [x] Freeze and commit the exact paired registrations before either job starts. Replay the anchored bundles, match their controls and metadata eligibility, and derive a paired development report or withhold both scores. Verify recovery from a partial commitment and reject a replacement plan.
- [ ] Compare sealed original synchronous bundles using the old and new code. Require unchanged reports and independent replay of the batch report inputs.

### 4. Qualify real endpoints before registering a replacement

- [ ] Use one new public task per provider to test the integrated path from submission through fresh-process retrieval and the pinned sandbox. Retain the existing probe and interrupted study evidence.
- [ ] Freeze and timestamp the new matched Protected Hard plans, controls, input rosters, and limits. Run the complete pair and preserve terminal artifacts. Verify both after controls and replay on an independent host before presenting a verified result.
