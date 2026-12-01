# Private holdout intake

Run the intake before using new tasks in a model campaign. It checks a
private task file against the complete pinned Qiskit HumanEval Normal and
Hard corpus, any explicitly supplied development corpus, and other families
in the same private file. The two variants of one family form a pair.

## Inputs

Keep the split and any exposed development material outside the checkout.
The split is a JSON object with fields `schema_version` set to `"1"`, a
distinct `version` string, and a nonempty `families` array. Each family has
these fields.

| Field | Contents |
| --- | --- |
| `author` | The declared author identity used in the review record |
| `authored_on` | The documented authorship date in ISO format |
| `license` | The license identifier or applicable license reference |
| `authorship_evidence_sha256` | SHA-256 of the retained authorship and provenance evidence |
| `tasks` | Exactly one Normal and one Hard `JudgeTask` sharing family ID, task ID, and entry point |

Use the existing [JudgeTask record](../../engine/src/graybench/datasets.py)
with a [PublicTask](../../engine/src/graybench/contracts.py), reference
solution, checker code, and difficulty label. Normal uses the
`function_completion` format and stores the reference as a suffix to the
public prompt. Hard uses `standalone_function` and stores a complete
reference. Put private tests and seeds in the held-out artifact or retain
the exact companion files in the access-controlled evidence record. A
reference to external evidence is a declaration for reviewers to verify.

Each `--development` file is a JSON array of `JudgeTask` or `PublicTask`
records. Use public records for revised prompts whose historical reference
uses a different interface. The report counts how many records include a
Python reference, so readers can tell where code comparison was possible.
Include every available development or calibration corpus. Keep the
supplied files and their order when replaying the assessment.

## Screen and reproduce

From `engine/` with the pinned dataset cache already available:

```sh
uv run --locked --extra dataset graybench holdout-screen PRIVATE_SPLIT.json CACHE PRIVATE_REPORT.json \
  --development EXPOSED_TASKS.json
uv run --locked --extra dataset graybench holdout-screen PRIVATE_SPLIT.json CACHE PRIVATE_REPORT.json \
  --development EXPOSED_TASKS.json --check
```

The command records the input hashes, engine digest, comparison sources and
matching task identifiers. It parses Python references and checkers without
running them or calling any provider. A check rebuilds the exact report and
leaves the saved file untouched. Replay with the recorded engine source.

Normalize prompt words and compare sequences of three consecutive words.
For code, strip docstrings, compare exact parsed Python, then compare a
structure that keeps node order, literal types, imports and attribute
names while removing local names and literal values. Near-overlap flags
use 75% Jaccard similarity for prompt triples and 85% for five consecutive
Python structure tokens. The settings are frozen in the report. Identical
task IDs or family IDs are also flagged. Keep the report private because
its task identifiers and overlap records can reveal the composition of the
split.

Review every flag and record the disposition outside the generation path.
Different tasks can have similar implementations and semantic duplicates
can evade a lexical screen. The declaration, file hashes, and overlap check
leave independent authorship, licenses, access history, prior exposure,
oracle adequacy, and release approval for review. Keep the verified input
hash in the preregistered release evidence before any submissions. The
intake report keeps publication eligibility false. Timestamped evaluation
sets offer a precedent for recording task provenance. [LiveCodeBench paper](https://arxiv.org/abs/2403.07974)

## Verification

Windows and Linux built the same report from one deliberate renamed copy
of a public Qiskit family. Both versions flagged the original reference
structure. The screen checked all 302 pinned records and 286 public
prompts from the frozen Protected plans. It used zero provider calls and
executed no candidate code. This fixture belongs to development evidence.
[Verification receipt](artifacts/holdout-screen-smoke-2026-12-01.json)
