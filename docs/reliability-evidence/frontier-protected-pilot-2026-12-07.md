# Frontier Protected pilot

GrayBench graded one batch answer per model on six Qiskit HumanEval Normal
tasks using the Protected evaluator. The task IDs were 0, 1, 2, 20, 66, and
104. Each submitted request matched the corresponding request in its
model's registered 143-task run. The registration used the prompts in the
Protected task contracts with no additional system prompt or tools.

| Model | Passed | Other judgments | Estimated batch usage |
| --- | ---: | --- | ---: |
| GPT-6.2 Astra | 6/6 | 0 | $0.12 |
| Claude Fable 5.2 | 5/6 | 1 test failure | $0.49 |
| Gemini 4 Carbon | 4/6 | 2 candidate-format errors | $0.92 |

Each model passed all 12 opening and all 12 closing controls. Provider
metadata matched before and after each batch. Windows independently
reproduced every sealed Linux report. These scores describe the six selected
tasks and are development evidence. The two Gemini candidate-format errors
were responses that reached the 32,768-token output cap. The usage estimate
includes reasoning tokens and uses documented batch rates.

The collection script initially stopped before closing controls because it
checked the wrong field in the successful grading result. The original
sealed bundles retain the pending-control state. The continuation ran the
closing controls against the same ledgers and created new sealed bundles
with the same registrations, provider metadata, and recorded judgments.
The continuation and independent verification made zero provider requests.

The corresponding six-task Hard registrations passed all 36 opening
controls before submission. Each of their 18 frozen requests also matched
its full-cohort request. The receipt captures their pre-submission state.

[Per-model controls, outcomes, usage, and bundle digests](artifacts/frontier-protected-normal-pilot-2026-12-07.json)
