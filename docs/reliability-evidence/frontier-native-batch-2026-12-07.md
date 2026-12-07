# Frontier Native Batch comparison

GrayBench requested one answer per task on each 143-task offline suite. The
protocol uses the pinned task prompts without an added system prompt or tools.
The `unique_entrypoint_fence_v7` extraction policy and the Native evaluator
image were fixed before generation. Each suite requires 286 expected control
verdicts before generation and another 286 after grading. Results on this
branch are development evidence.

## GPT-6.2 Astra Hard

**101/143 passed (70.63%).** OpenAI Responses Batch returned all 143 answers
under model ID `gpt-6.2-astra`, each with a completion status of `completed`.
GrayBench requested high reasoning effort and a 32,768-token output cap.
The provider-reported model metadata matched before and after the batch.
[OpenAI model documentation](https://developers.openai.com/api/docs/models/gpt-6.2-astra)

The Native evaluator recorded 101 passes, 40 test failures, and two candidate
errors. Thirty-two test failures were assertion failures. All 42 non-passing
verdicts were recorded in the test phase. Both rounds of reference controls
passed. Windows reproduced the Linux report from the sealed ledger using the
same analysis source.
[Result, outcome counts, and ledger digests](artifacts/frontier-native-astra-hard-2026-12-07.json)

A fresh execution of every saved answer in the pinned Linux sandbox repeated
all 143 verdicts. The replay used the original extraction rule, evaluator,
and test bytes, with zero new model requests.
[Fresh execution receipt](artifacts/frontier-native-astra-hard-fresh-execution-2026-12-07.json)

The Quantum Leap paper’s earlier GPT-6 Astra scored 482/715 (67.41%) after
filtering its published verdicts to the same 143 Hard task IDs. The difference
is 3.22 percentage points. The paper used a different model revision, five
samples per task, an added generation prompt, and a historical evaluator.
[Published score audit](external-baseline-comparability.md#published-scores-on-the-offline-task-ids)

## Claude Fable 5.2

| Suite | Pass@1 | Test failures | Candidate errors |
| --- | ---: | ---: | ---: |
| Normal | 131/143 (91.61%) | 11 | 1 |
| Hard | 111/143 (77.62%) | 23 | 9 |

Anthropic Message Batches returned all 286 answers under `claude-fable-5-2`
with `end_turn` status. GrayBench requested a 32,768-token cap and used
Anthropic’s adaptive thinking with its documented default high effort.
Both rounds of reference controls passed in each suite. The reports replayed
on Windows with the frozen analysis source. The registered request digests
matched the frozen setup for all 286 requests.
[Normal receipt](artifacts/frontier-native-fable-normal-2026-12-07.json) ·
[Hard receipt](artifacts/frontier-native-fable-hard-2026-12-07.json) ·
[Anthropic model documentation](https://platform.claude.com/docs/en/models/fable-5-2/migration-guide)

Three Hard responses contained two Python blocks defining the required
entry point. The frozen extractor rejected each as ambiguous. Running the
two blocks from each response individually yielded one pass and one failure
on Task 2, two failures on Task 42, and two passes on Task 95. The Task 2
verdict depends on which block is selected. The diagnostic used the saved
answers and kept all three original judgments in the reported score.
[Extraction diagnostic](artifacts/frontier-native-fable-hard-extraction-audit-2026-12-07.json)

The two Hard batches used identical user prompt text on all 143 tasks. Both
models passed 94 tasks. Astra alone passed seven, Fable alone passed 17, and
neither passed 25. These are observed counts for one answer per model per task.
The task-to-prompt digest map has SHA-256
`3c598040c967ae235cea973ed4c247f2b47f2b2e7d18d2865f6cd9ab96dd02e9`.
