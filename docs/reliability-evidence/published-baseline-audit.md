# Auditing published Qiskit HumanEval baselines

`baseline-audit` records what a published score discloses and checks those
conditions against a frozen GrayBench setup. It uses the same task and request
validation as GrayBench's comparison planner. Run it from the engine revision
that created the plan so its source and adapter checks can succeed.

The records cover the original 101-task paper, the two Qwen2.5-Coder-14B-Qiskit
rows from IBM's normal and hard table, and ScienceEval's Gemini 2.5 Pro and
Qwen3-8B results. The ScienceEval records cite the separate public runner and
pin its public dataset by SHA-256. [QHE paper](https://arxiv.org/html/2406.14712v1) ·
[IBM table](https://qiskit.qotlabs.org/docs/guides/qiskit-code-assistant#available-models) ·
[ScienceEval table](https://github.com/ScienceOne-AI/ScienceEval/blob/1683e4987bab03b706307b5cb9b4a46e8fed5e89/README.md#-evaluation-results)

## Run the audit

From `engine/` with the pinned dataset cache and a current frozen setup:

```sh
uv run --locked --extra dataset graybench baseline-audit \
  ../docs/reliability-evidence/baselines/qhe-paper-granite-8b-code-qk.json \
  SETUP.json CACHE PAPER-AUDIT.json

uv run --locked --extra dataset graybench baseline-audit \
  ../docs/reliability-evidence/baselines/scienceeval-gemini-2-5-pro.json \
  SETUP.json CACHE SCIENCEEVAL-AUDIT.json --reference-jsonl Qhumaneval.jsonl
```

Obtain `Qhumaneval.jsonl` from the URL in the baseline record. The command reads
the local file and checks its raw SHA-256 before parsing it. Files can cover a
subset of task IDs and must contain one QHE task per line with `task_id`,
`prompt`, `entry_point` and `test` strings. Omit the file to audit the
published conditions with the reference corpus marked `not_supplied`. The output is
canonical JSON and the CLI reports its SHA-256. Repeating the audit with the
same engine source and inputs produces identical bytes. The command requires a
new output file and performs no model calls, candidate execution or ledger writes.

## Interpret the results

- `condition_checks` compares declared fields. `matches` means the compared
  values agree, `differs` means they disagree, and `unknown` means one or both
  sides lack a value in the same representation. Name equality covers the
  published and requested labels. Actual model weights, effective decoding
  and reasoning settings, and observed runtime require run evidence.
- `published_baseline.conditions` describes the reported score. Source notes
  can describe related material whose use in the scored run is unknown. Leave
  task count and keys null when the publisher supplies a dataset without showing
  which tasks contributed to the published score.
- `reference_corpus` joins task IDs within each planned suite and locates exact
  string differences. Planned prompt differences refer to the public task
  text before the provider renders its request. Pinned upstream test differences
  refer to the original dataset strings even for a plan that uses revised
  judgments. The report leaves the link between this corpus and the published
  score unverified.
- `graybench_plan` binds the setup bytes, the protocol, the task dataset and
  request roster. A native or protected plan can be audited before running it.
  The report classifies the published result as a contextual reference and
  carries no local score or score delta.

## Verified offline audits

On 2026-11-28, the CLI audited all four baseline records against native plans
with 143 tasks per suite. The paper's 101-task denominator differed from both
plans. The two IBM suite labels matched their corresponding plans. The exact
IBM score denominators and evaluator runtimes remain unknown.

The ScienceEval public file covers all 143 planned IDs in each native suite
and eight additional IDs. Exact string differences among the shared IDs were:

| Planned track and suite | Shared IDs | Public prompt | Entry point | Pinned upstream test |
| --- | ---: | ---: | ---: | ---: |
| Native normal | 143 | 21 | 3 | 133 |
| Native hard | 143 | 143 | 3 | 143 |
| Protected normal, tasks 2 and 20 | 2 | 2 | 2 | 2 |

A separate check read the two pinned Parquet files directly and reproduced
every native difference ID. It confirmed that both planned protected prompts
were compared against the external file. A rerun with a fresh copy of the
pinned ScienceEval file reproduced the native normal report byte for byte.
The conditions-only variant retained the source metadata with
`comparison_status: not_supplied`.

The targeted engine regression passed 105 tests with nine skips. The audit
reports and plans are retained in
`outputs/published-baseline-audit-20261128-verified/` in the calling workspace.
Its `verification.json` records every report hash. The two native ScienceEval
reports have SHA-256 values
`2349a6242ce2bae9b67685f45ca17a693fcdcd32dd3712e3624e759b93c62e9c` and
`811fbf11cdedd7eac8620408ecb6074422731bdc8204b41580a01f524ca8a2f9`
for normal and hard respectively.

## Qwen3 8B and Gemini development plans

The [Qwen3-8B reference](baselines/scienceeval-qwen3-8b.json) records
ScienceEval's published 23.18%. Its public
corpus and runner are pinned separately from the table entry. The table gives
no checkpoint, quantization, decoding configuration, per-task results, or
run record linking that score to the public corpus. The supplied reproduction
settings describe ScienceOne models. [ScienceEval results and settings](https://github.com/ScienceOne-AI/ScienceEval/blob/1683e4987bab03b706307b5cb9b4a46e8fed5e89/README.md#-evaluation-results)

The audit used the frozen local Ollama `qwen3:8b` setups and the pinned
ScienceEval corpus. Every planned ID appears in the reference file, which
also contains eight additional IDs. The table counts exact string
differences among the 143 shared IDs.

| GrayBench condition | Public prompt | Entry point | Pinned upstream test |
| --- | ---: | ---: | ---: |
| Native Normal | 21 | 3 | 133 |
| Native Hard | 143 | 3 | 143 |
| Strengthened Normal | 141 | 8 | 133 |
| Strengthened Hard | 143 | 8 | 143 |

The strengthened rows compare the configured public prompts and entry points
with the reference corpus. Their test column compares the pinned upstream
strings. The strengthened judge recipes are bound separately by the setup.

Audits of the corresponding Gemini 3.8 Flash setups compare the same task
conditions against ScienceEval's separate Gemini 2.5 Pro record. The original
paper used 101 tasks. IBM reports using model-specific system prompts and
lists a different Qwen model. The audit classifies the published percentages
as contextual references and emits no local score delta. [QHE paper](https://arxiv.org/html/2406.14712v1) ·
[IBM table](https://qiskit.qotlabs.org/docs/guides/qiskit-code-assistant#available-models)

The four Qwen3-8B audits and the eight companion results are retained in the
calling workspace under
`outputs/gemini-qwen-development-20261128/published-baselines/`. The audits
used the frozen plans and made zero model calls. No model answers or
isolated judge results were available for these plans.
