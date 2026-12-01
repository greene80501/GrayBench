# Runtime and answer-format prompt study

An earlier development trial added the evaluator versions and a code-only
instruction together. The two-factor study derives four full campaign setups
from one frozen base. It varies each instruction separately and together.
[Reliability plan](../RELIABILITY_PLAN.md#9-freeze-prompts-and-extraction-rules) ·
[Prompt sensitivity research](https://arxiv.org/abs/2310.11324)

| Condition | System instruction after the common opening |
| --- | --- |
| Control | None |
| Runtime | The code will run with Python 3.12.14 and Qiskit 2.4.2. |
| Format | Return only Python code in the form the task requests. Omit Markdown and prose. |
| Both | Runtime text followed by format text |

All four start with “Follow the task in the user message.” This keeps the
system-instruction field present in every condition. The standard task-only
base supplies the exact same user message for each one. The planner verifies
every HTTP request against the adapter's task-only request and accepts only
the declared system field difference. The model, generation parameters,
repeats, task, extractor, judge and resource settings all come from the base.
The image must have one of the two historically measured fingerprints with
the disclosed Python and Qiskit versions. [Runtime measurements](../../engine/runtime/README.md)

Use this with a protocol 3.3 setup created by `native-plan`, `protected-plan`,
or `campaign-plan --protocol-version 3.3`. A new directory receives
`plan.json` and the four named setup files. To check a proposed held-out
cohort, pass `--target-setup TARGET.json` at planning and analysis. The planner
rejects shared task families, including across normal and hard.

```sh
graybench prompt-study-plan BASE.json CACHE STUDY
graybench prompt-study STUDY/plan.json BASE.json RUNS.json CACHE REPORT.json
graybench prompt-study-verify STUDY/plan.json BASE.json RUNS.json CACHE REPORT.json
```

Use the four setup files with the corresponding campaign creation and step
commands. `RUNS.json` maps each named condition to its `ledger` path and
`run_id`. Planning, reporting, and verification make no provider requests.
The legacy four-arm report retains detailed response and judgment rows
from the ledgers.

## Code-only instruction versus the task alone

Select `--method format-only-v1` to freeze two conditions from the same base.
The control sends the exact task-only request. The format condition adds one
system sentence asking for a single Python answer in the form the task
requests, without Markdown or prose. Both use the same model settings, task
IDs, extraction policy, judge and runtime limits.

```sh
graybench prompt-study-plan BASE.json CACHE STUDY --method format-only-v1
graybench prompt-study STUDY/plan.json BASE.json RUNS.json CACHE REPORT.json
graybench prompt-study-verify STUDY/plan.json BASE.json RUNS.json CACHE REPORT.json
```

The plan contains `control.json` and `format.json`. Record a distinct ledger
run ID for each in `RUNS.json`. This mode uses the immutable evaluator from
its base setup and sends no runtime-version disclosure to either arm. Its
report lists pass fractions, extraction rejection and provider-reported
output-limit finishes. Per-sample entries retain the finish classification
and evidence digests. Raw generation, provider and judgment payloads stay
in the ledgers. The existing replay gates withhold contrasts for incomplete
evidence or incompatible observed conditions.

The study measures the effect of this one system instruction on the
selected model and protocol. The report records descriptive differences
without certifying plan timing or randomizing dispatch order.

The local planning check verified 143 control and 143 treatment requests
per suite on the current qualified image. It compared each control with
its exact base request and each treatment with the base plus the system
message. It made zero model requests.
[Plan verification](artifacts/prompt-format-only-2026-12-01/summary.json)

### Local Qwen3 8B pilot

A local Ollama pilot ran six paired tasks per suite with the task-only
request and the same request plus the code-only system message.

| Suite | Task alone | Code-only instruction | Extraction rejections |
| --- | ---: | ---: | --- |
| Normal | 2/6 | 3/6 | 0 in both arms |
| Hard | 2/6 | 3/6 | 1 with task alone and 0 with the instruction |

The rejected Hard reply reached its output limit. Its paired reply
reached the judge and still failed. The additional Hard pass came from
another task. Both arms also passed extraction on the Normal task that
changed from a failure to a pass. These are single samples on six tasks
per suite. The results describe this pilot's observed answer changes.
[Pilot receipt](artifacts/prompt-format-only-2026-12-01/qwen3-8b-local-pilot.json)

## Interpretation

The report accounts for every task and replicate. It replays the captured
responses, model observations, host context and frozen extraction. Format
rejection means the extractor rejected or could not process that answer.
A string the extractor accepts can still fail when the worker compiles or
executes it. Definitive differences are withheld if any condition has missing
answers, missing judgments, unobserved model metadata or model drift.
Contradictory evidence fails verification. Multiple reported system
fingerprints block the contrasts even when the same mixture appears in all
four conditions.

For each suite the report gives exact fractions for first-answer success and
extraction rejection. The runtime contrast averages the two within-format
differences between conditions with and without the runtime text. The format
contrast averages the two within-runtime differences. The interaction is the
difference between those paired differences. These are descriptive comparisons. The
report keeps observed dispatch timestamps and does not infer randomization,
independently attest plan timing, select a winning prompt or certify a score.

## Local verification

The normal and hard fixture studies drove the actual adapter, HTTP client,
protected campaign scheduler, SQLite ledger and semantic checker. A local
server returned a well-formed wrong answer, a correct answer, an answer with
two competing code blocks and a second correct answer. The parser rejected
the ambiguous answer. Separate incomplete runs returned HTTP 503 in the
last condition and withheld both contrasts. The verifier reproduced all
four reports from their ledgers and rejected changed reports.

The tests use authored answers and restrict candidate execution to those
fixtures. They make zero real model calls and run without Docker. They verify
the study wiring and withholding rules. This exercise measures no model's
sensitivity to either instruction.

The local `outputs/prompt-factor-study-final-loopback-20261128.json` receipt
binds the exact source, four plans and four reports. The saved report SHA-256
values are listed below.

| Suite | Complete fixture | HTTP 503 fixture |
| --- | --- | --- |
| Normal | `592e097844b4f30d737f64ee81f380629ac3ebf89f70fe83437534556a8dff47` | `c015b516d36e1002d0e93ac0ae140645d86f2f40231d30c0be1d811444632e47` |
| Hard | `9d4aa3a862b6957952b6e67c37c193d233e7545c651bad9c8863857238dde223` | `a337e58bbcabdeed99c164ea9441cebc3e7f9ed2fa4ad4b401504f2a73106fca` |
