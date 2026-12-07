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

The Quantum Leap paper’s earlier GPT-6 Astra scored 482/715 (67.41%) after
filtering its published verdicts to the same 143 Hard task IDs. The difference
is 3.22 percentage points. The paper used a different model revision, five
samples per task, an added generation prompt, and a historical evaluator.
[Published score audit](external-baseline-comparability.md#published-scores-on-the-offline-task-ids)
