# Judge saved model answers again

For V2 JSONL exports, use the separate [archived pilot replay](v2-pilot-rejudging.md).

Use a new development setup to test how an extraction or judge change
affects an archived run. GrayBench reads the existing answers from
SQLite and sends their original text to the destination judge. The
source generation and judgment rows stay in the original ledger.
The new verdicts go into a separate JSONL evidence file.

Create `TARGET.json` with the supported campaign planner for the
destination judge. Use the same model endpoint, request settings, system
prompt, ordered task keys and sample count as the source run. You can
omit the credential labels in the destination model specification when
its capability evidence does not require them.
The old protocol still identifies the original model and credential
scope as recorded. The commands make zero model requests.

```sh
graybench saved-answer-plan ARCHIVE.sqlite RUN_ID TARGET.json CACHE PLAN.json
graybench saved-answer-run ARCHIVE.sqlite PLAN.json TARGET.json CACHE VERDICTS.jsonl
graybench saved-answer-verify ARCHIVE.sqlite PLAN.json TARGET.json CACHE VERDICTS.jsonl
```

The plan binds the complete sample roster, source protocol and chain
head, destination setup and engine source. It checks the destination
request path and body against every prepared attempt found in the source
ledger, including attempts that returned no answer. A never-attempted
slot has no saved request body to match. A changed public prompt or
request setting can invalidate the comparison even when task IDs match.

These commands also accept a Batch run ID and its sealed ledger. The Batch
plan binds the registration, recorded result import and original shard and
sample roster. It checks every registered request's path, body and public
headers. It rebuilds the import from its captured provider evidence in the
same read-only snapshot and requires that import to match the recorded rows.
Conflicting, missing or superseded result evidence stops replay. The plan
records any original judgments, including unresolved outcomes, so the report
can show verdict transitions with the new judge.

Use a stable source snapshot for all three commands. Any append to that
ledger changes its chain head and requires a new plan. SQLite opens the
source read-only and can touch coordination sidecar files in WAL mode.
For a sealed source directory, use the rollback-mode database from a
[ledger bundle](artifacts/ledger-bundles-2026-11-28/README.md).

The run checks the local Docker context and required image IDs before
claiming a result. The evidence file is created exclusively. Each
started and completed judgment is recorded separately and bound to the
saved completion and destination task judge. The evidence reader caps
individual records at 256 MiB for this workflow.

After an interrupted run has stopped, continue it with the same archive,
plan, setup, and engine checkout. Choose a new output file for the recovered
replay.

```sh
graybench saved-answer-run ARCHIVE.sqlite PLAN.json TARGET.json CACHE RECOVERED.jsonl --resume-from VERDICTS.jsonl
graybench saved-answer-verify ARCHIVE.sqlite PLAN.json TARGET.json CACHE RECOVERED.jsonl
```

Recovery verifies every recorded verdict against the archived answer and
frozen task judge. It copies the original evidence bytes and records the
interrupted claim before retrying that answer. Completed cases are reused.
A local lock refuses recovery while the previous writer is active. The
source file must have a single filesystem link so recovery can find that
writer's lock. A truncated record requires adjudication before recovery.

Verification executes no saved code and requires no Docker daemon. It
checks the roster, result chain and captured verdicts. Missing returns,
interruption, and unscorable verdicts leave the saved-answer pass
fraction empty. Verdict transitions remain available for the evidence
that was recorded. These are development diagnostics using the original
answers, with publication eligibility always false.

## Verification

The planning command prepared four archived runs without changing their
database hashes. The GPT-4o mini, Gemini 3.8 Flash and Ollama Qwen3 runs
each retained two answers. The archived Gemini 2.5 Flash run retained
two planned slots and zero answers. The destination used the current
version 3 extractor and the same Task 0 public request. Docker
preflight stopped the GPT-4o mini run before it created verdict evidence.
The empty Gemini 2.5 archive stopped with zero answers to judge.

Normal and hard fixture tests verify that returned empty strings reach
the judge, unanswered slots stay unscored, and partial evidence retains
its pending sample. The verifier rejects a changed archive, a changed
request even if no response returned, and a rehashed verdict with the
wrong completion digest. The fixture verdicts are controlled test
outputs.

A separate fixture replayed two authored answers per suite through the
production graph worker and trusted checker in local processes. The
archived v1 extractor had rejected all four responses. The destination
v3 extractor selected the intended functions, and the checker accepted
the two correct circuits and rejected the two with the wrong qubit
count. The source hash was identical after rejudging. The CLI verified
the same verdict file offline. The focused regression passed 62 tests
with one skip. The fixture ran zero containers and made zero model
requests. [Hosted archive records](hosted-generation-conformance-2026-09-27.md) ·
[Ollama archive record](ollama-generation-conformance-2026-09-27.md)

## Compare two saved-answer replays

Use the [paired comparison tool](compare_saved_answers.py) with the archived
engine that made both replay plans. It verifies the archived requests and
each verdict with that engine. The pair must use the same ordered task
roster, sample count, public inputs and frozen judge. The pair plan retains
the audited provider settings. The comparison is development evidence.

From the archived `engine/` directory, set `COMPARE` to the absolute path of the tool linked above.

```sh
uv run --locked --extra dataset --extra qiskit python "$COMPARE" plan \
  CACHE PAIR.json LEFT_PLAN.json LEFT_SETUP.json RIGHT_PLAN.json RIGHT_SETUP.json \
  --seed 52 --configuration-comparison "same public prompts and judge, provider defaults"
sha256sum PAIR.json

uv run --locked --extra dataset --extra qiskit python "$COMPARE" verify \
  CACHE PAIR.json REPORT.json LEFT_PLAN.json LEFT_SETUP.json RIGHT_PLAN.json RIGHT_SETUP.json \
  LEFT.sqlite LEFT.jsonl RIGHT.sqlite RIGHT.jsonl --plan-sha256 SAVED_PAIR_SHA256
```

Record the plan hash separately before analyzing the verdicts. The verifier
checks the supplied hash and reconstructs the plan, including the analysis
script's own hash. It withholds the paired score if either replay has missing
answers, incomplete verdicts or an unresolved outcome. A complete report gives
per-task results and a paired family-bootstrap interval conditional on the
observed answers. The command makes zero model requests.


## Verify the reference checks around a replay comparison

The [reference verifier](verify_replay_references.py) rebuilds the paired
score from both archives and verdict logs. It then verifies that two sealed
reference ledgers ran the same checkpointed controls for that exact task
roster, judge and runtime. For replays outside a live campaign ledger, the
reference checks use two distinct reference-only runs. Each uses the
`before` phase in its own ledger. Complete and seal the first run before
grading. Start the second run after both replays finish. Keep each run ID
and bundle manifest SHA-256 with the comparison plan hash.

From the archived engine directory, set `VERIFY_REFS` to the absolute path
of the linked verifier and keep it beside `compare_saved_answers.py`.

```sh
uv run --locked --extra dataset --extra qiskit python "$VERIFY_REFS" \
  CACHE PAIR.json REPORT.json LEFT_PLAN.json LEFT_SETUP.json RIGHT_PLAN.json RIGHT_SETUP.json \
  LEFT.sqlite LEFT.jsonl RIGHT.sqlite RIGHT.jsonl --plan-sha256 PAIR_SHA256 \
  --before BEFORE_BUNDLE BEFORE_RUN BEFORE_MANIFEST_SHA256 \
  --after AFTER_BUNDLE AFTER_RUN AFTER_MANIFEST_SHA256
```

The report records the verified bundle identities, verdict hashes and
complete comparison. Every recorded replay event must fall between the end
of the first reference run and the start of the second. Ordering uses local
ledger and replay timestamps. The report remains development evidence and
the verifier makes zero provider requests.
