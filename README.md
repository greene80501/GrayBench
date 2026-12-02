# GrayBench

GrayBench runs Qiskit HumanEval code-generation experiments in Normal and Hard.
The Python 3.12 engine records the model, requests, responses, evaluation
environment, and judgments so each run can be replayed and audited.
It supports OpenAI, Gemini, Ollama, compatible Chat Completions endpoints,
and [additional adapters](engine/README.md#campaigns-and-provenance).

| Track | What it evaluates |
| --- | --- |
| Native | Uses the pinned Qiskit HumanEval prompt and original tests. Candidate code and tests share a sandboxed Python process, so candidate code can inspect the tests at runtime. |
| Protected | Keeps trusted tests outside the candidate container. Each selected condition freezes its public task contract and judgment rules. Revised contracts can differ from Native. |

Each standard offline run covers **143 of 151 tasks** in one suite. The eight
tasks per suite requiring external services stay in the exclusion report.
In the checked-in Protected plans, the public prompt differs from Native for
141 of the 143 offline tasks in each suite. Report each track and suite on its
own. Within a paired comparison, GrayBench checks that both models receive the
same task text. [Paired request audit](docs/reliability-evidence/paired-comparisons.md#auditing-the-prepared-requests)

The current engine supports development experiments with verified Linux
sandbox checks. Full task qualification and independent admission remain open.
[Docker qualification](engine/runtime/README.md#current-engine-docker-qualification) ·
[Reliability plan](docs/RELIABILITY_PLAN.md)

For a first end-to-end run, follow the [one-task Ollama walkthrough](engine/README.md#one-task-ollama-run).

## Prepare a plan

With uv installed, run these commands from the repository root. The inventory step downloads
and verifies the two pinned datasets. It can reuse an existing dataset cache.

```sh
cd engine
uv sync --locked --extra dataset --extra qiskit
uv run --locked --extra dataset --extra qiskit graybench inventory ../data/datasets --download
```

The [example model](engine/examples/ollama-qwen3-8b.json) targets Qwen3 8B on
local Ollama. Planning works without a running model or API key. For another
model, provide its adapter, exact model ID, endpoint, and any declared settings
in a model spec. Use an environment variable name for hosted credentials and
keep the value outside the spec. [Provider configuration](engine/README.md#campaigns-and-provenance)

Use the [external adapter walkthrough](docs/reliability-evidence/external-adapter-model-metadata.md#install-an-adapter-and-plan-a-run)
for an API with its own JSON request and response format.

Replace `IMAGE_ID` and `PARSER_IMAGE_ID` with the immutable local image IDs,
including the `sha256:` prefix. The parser image is for the Protected QPY
condition. Build and verify both images from a clean checkout using
the [evaluator and parser recipe](engine/runtime/README.md).
Planning freezes those identities. Dispatch checks that the selected images are available.

```sh
uv run --locked --extra dataset --extra qiskit graybench native-plan examples/ollama-qwen3-8b.json ../data/datasets native-normal.json --name native-normal --label "Pinned normal offline" --suite normal --image IMAGE_ID --extraction unique_entrypoint_fence_v6 --exception-policy test_exception_is_failure_v1
uv run --locked --extra dataset --extra qiskit graybench native-plan examples/ollama-qwen3-8b.json ../data/datasets native-hard.json --name native-hard --label "Pinned hard offline" --suite hard --image IMAGE_ID --extraction unique_entrypoint_fence_v6 --exception-policy test_exception_is_failure_v1
```

These Native plans use the same extraction rule for both suites. It accepts
raw Python and can select the only fenced block that defines the requested
function. A Normal answer that supplies only the function body uses the pinned
prompt as its prefix. An exception reported by the pinned test is scored as a
failure under these plans. The plan freezes both rules before generation.
[Literal Native reproduction conditions](docs/reliability-evidence/native-answer-format-conditions.md)

```sh
uv run --locked --extra dataset --extra qiskit graybench campaign-plan examples/ollama-qwen3-8b.json ../data/datasets protected-normal.json --name protected-normal --image IMAGE_ID --parser-image PARSER_IMAGE_ID --task-conditions examples/qhe-protected-development-conditions.json --offline-suite normal --protocol-version 3.3 --extraction unique_entrypoint_fence_v6
uv run --locked --extra dataset --extra qiskit graybench campaign-plan examples/ollama-qwen3-8b.json ../data/datasets protected-hard.json --name protected-hard --image IMAGE_ID --parser-image PARSER_IMAGE_ID --task-conditions examples/qhe-protected-development-conditions.json --offline-suite hard --protocol-version 3.3 --extraction unique_entrypoint_fence_v6
```

GrayBench retains the original response and the extraction outcome for both
tracks. The version 6 parser preserves literal backticks within valid Python
and rejects competing definitions of the requested function.
[Version 6 verification](docs/reliability-evidence/current-admission-review-packet.md#checks-for-parser-v6)

## Run and verify

1. Freeze a [checkpointed reference plan](docs/reliability-evidence/campaign-sentinels.md#resume-a-large-reference-check)
   with a correct and incorrect authored control per task. Create the ledger
   with `native-create --sentinel-plan` for Native or
   `campaign-create --sentinel-plan` for Protected. Use the run ID returned by
   creation in all subsequent commands.
2. Run `sentinel-check --phase before` against the frozen controls in local
   Docker. A successful check opens the dispatch gate.
3. Record provider metadata with `campaign-observe`, then run `campaign-run`.
   Dispatch may incur API charges. Use the same ledger and run ID to continue
   after a step limit or `predispatch_metadata_unavailable`. An uncertain
   generation delivery keeps the run incomplete and requires explicit closeout.
   [Dispatch and recovery](engine/README.md#campaigns-and-provenance)
4. After all judgments, run `sentinel-check --phase after`. Use `summary`
   for outcomes and coverage, `verify-ledger` to verify the event chain, and
   `ledger-bundle` with `ledger-bundle-verify` to export and replay evidence.
   [Ledger bundle verification](docs/reliability-evidence/artifacts/ledger-bundles-2026-11-28/README.md)
5. For comparisons, freeze paired plans before dispatch and use matched
   task scope, track, prompt conditions, and judgment protocol.
   [Paired comparison procedure](docs/reliability-evidence/paired-comparisons.md)

Historical V2 commands and pilot references are in the
[archived README](README-v2.md). See the [engine reference](engine/README.md)
for protocol versions, reports, and qualification evidence.
