# Attempt recovery contract of the development engine

This is a source-and-local-test audit at analysis-source digest
`05438b07b272b0d1ae8af293c8704e886d1ef2e6dd8538b88f162e335108aa0e`.
It documents behavior the replacement must preserve or explicitly revise.
No provider or model was called, and these tests do not certify a release.

On Windows with the engine virtual environment, the following focused tests
completed:

```text
pytest -q tests/test_campaign.py tests/test_ledger.py \
  tests/test_attempt_model_observation.py tests/test_model_observation_timing.py
45 passed
pytest -q tests/test_evaluation_campaign.py
5 passed, 1 skipped
```

The source and tests establish these distinct persisted states:

| Durable boundary | Current restart/next-step result | Evidence |
| --- | --- | --- |
| No attempt committed | The sample is ready for its first dispatch. | `Ledger.dispatch_state`; `test_source_drift_prevents_any_network_call` |
| Attempt intent committed, no delivery committed | The sample is `unresolved_delivery`; the runner does not replay. The ledger cannot tell whether the HTTP request went out. | `test_uncertain_delivery_stops_without_automatic_replay`; `test_unfinished_delivery_keeps_its_distinct_stop_reason` |
| Ambiguous delivery committed | The sample remains `unresolved_delivery`, including after a timeout. | Same tests; `Ledger.dispatch_state` |
| Explicit transient HTTP error committed | A retry of the same prepared request is permitted after frozen backoff and a fresh model observation. Restart preserves the backoff. | `test_restart_respects_persisted_backoff_and_never_replaces_answer`; `test_retry_binds_a_fresh_pair_of_observations` |
| Returned answer committed | The sample cannot generate another answer, including when the text is empty. | `test_empty_return_cannot_be_retried`; `test_empty_answer_and_permanent_rejection_are_never_retried` |
| Returned answer committed before its post-attempt model observation | The answer stays stored, but the run is `missing_post` and remains unscored. The post-observation token is returned to process memory by `finish_attempt` and cannot be recreated by an ordinary resumed call. | `test_missing_post_after_durable_return_cannot_be_silently_reobserved` |
| Post observation committed but protocol-3.3 timing check interrupted | The run is `missing_post_check` and remains unscored, even though the post observation row exists. | `test_crash_before_post_commit_check_keeps_run_unscored` |
| Judgment claim committed but judgment interrupted | The runner reports `unresolved_judgment` and does not silently rerun the oracle. | `test_interrupted_judgment_is_not_rerolled` |

These are conservative first-answer boundaries, but they are not a complete
recovery workflow. A pending delivery, missing post observation/check, or
unresolved judgment needs a terminal/adjudication path that preserves the
original attempt and evidence; an operator must not simply erase the claim or
resend the prompt. Any new release protocol should define the exact allowed
recovery evidence and which failures leave the run unscored. It must also
test process death at each durable boundary, reopening the same ledger before
deciding whether dispatch or judgment is allowed.

The retry identity check compares the prepared request digest, not an
observed exact wire request or non-secret credential/account scope. The
[request-scope probe](request-scope-provenance-audit.md) shows that changing
the credential under one environment-variable name leaves the digest
unchanged. The current tests' matching mock request bodies therefore cannot
prove matching account scope after a real process restart.

The current `rejected` classification is narrower than the desired proof of
non-acceptance: HTTP 429/500/502/503/504 status alone permits a retry, even
though the provider may have done model work. The separate
[503 ambiguity probe](http503-retry-ambiguity-audit.md) reproduces this risk
with a local mock. A release-safe retry needs provider-specific non-acceptance
or idempotent retrieval evidence; the passing recovery tests do not supply it.

The event chain, row bindings and append-only SQLite triggers protect against
accidental edits in this local engine. They do not provide an external chain
anchor or prove effective model settings. The replacement's publication gate
must check those separately.

Subsequent work added a narrow `recover-post-check` command for a committed
protocol-3.3 post observation missing only its timing check. It records the
actual recovery time and preserves a late violation; the other pending states
in this audit still need explicit adjudication.

The subsequent [terminal abandonment workflow](run-abandonment.md) supplies an
explicit close path for an incomplete run after workers have stopped. It retains
the exact pre-closure snapshot and every original record, blocks further
execution and keeps all scores withheld. It does not restore a lost observation,
retry an uncertain delivery or rerun an interrupted oracle. The audit above
remains historical evidence of its named source.

## Recovering a pre-dispatch metadata lookup

A Native Hard OpenAI development run recorded HTTP 504 from the model metadata
endpoint after 182 completed generations and judgments. That lookup belongs to
zero transport attempts. It occurred before dispatch of the next planned prompt.
The original stop and all 182 judgments remain in the verified ledger bundle.

New protocol 3.3 plans freeze `read_only_gateway_recheck_v1`. When an exact
built-in hosted model metadata GET records HTTP 502, 503 or 504, GrayBench
retains the failed observation and makes one immediate metadata recheck.
Dispatch still requires the newest observed identity to match prior valid
observations. A second gateway failure stops with
`predispatch_metadata_unavailable`. Running the same plan again rechecks
metadata before its next dispatch. The report exposes the count of preserved
gateway failures that were outside a generation attempt.

Frozen plans with only the pre-dispatch policy treat metadata failures attached
to an attempt as identity blockers. Successful observations with a different
identity, other HTTP responses, unverifiable captures and unsupported discovery
operations remain identity blockers.

A Linux socket rehearsal returned HTTP 504, then a matching metadata response,
one generation and matching post-dispatch metadata. The pinned Native sandbox
passed both control phases. Windows independently verified the resulting
ledger bundle with manifest SHA-256
`147a0ffe01e585d81552d70a510d05047f6201f87413f8f379bca56a78688734`.
The original OpenAI 504 capture also matches the new recheck conditions
under read-only inspection. Its original protocol and stopped status remain
part of the archived evidence.

## Post-generation metadata gateway errors

A Native Gemini Normal run received HTTP 503 from the model metadata endpoint
after saving its 135th answer. The original policy stopped the run, and the
paired comparison withheld the score. The captured failure qualifies under the
same read-only gateway evidence rules used for pre-dispatch checks.

New protocol 3.3 plans also freeze `postdispatch_metadata_policy`. For a returned
attempt with its live post-observation token, GrayBench links and persists an
eligible gateway failure before issuing one more GET. The final response uses
the original attempt's timing window and must match the observed model
identity. GrayBench checks time again after saving the first failure. A failed
or late recheck, backwards clock movement, identity change, or missing final
receipt still blocks scoring. This path sends no new generation request.

Earlier ledgers retain their original protocol and eligibility. The added
append-only table is optional when reading those ledgers. Paired plans must
agree on both metadata policies.


## Successful HTTP responses with unusable generation data

The transport checks that the parsed generation can be serialized into
the ledger while the HTTP response is still available. A serialization
or parsing error records an ambiguous delivery with the HTTP status,
response capture and diagnostic. The response capture follows the usual
credential redaction policy. Diagnostic text escapes non-scalar Unicode
so an error message itself can enter the ledger.

Local HTTP fixtures exercised a non-scalar code point in answer text,
non-finite token usage and a duplicate non-scalar JSON member. Each HTTP
200 receipt kept its exact bytes and body digest. A new ledger connection
verified the stored receipt and stopped at `unresolved_delivery` after
one request. No generation or benchmark verdict was recorded. Model
discovery also retains malformed JSON as an error observation.

The focused provider, ledger and batch suites passed 134 tests on Windows
and 134 on isolated Linux. The checks used local fixtures.
