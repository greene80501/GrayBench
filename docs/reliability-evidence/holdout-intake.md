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

## Freeze and review the screened split

Freeze a compact review target with the same inputs and engine used for the
screen. The command rebuilds the screening report and binds its exact bytes
and the private split digest. Keep the split, assessment notes and report in
the controlled review archive.

```sh
uv run --locked --extra dataset graybench holdout-review-target PRIVATE_SPLIT.json CACHE PRIVATE_REPORT.json TARGET.json \
  --development EXPOSED_TASKS.json
```

Each reviewer independently checks authorship, licenses, access and exposure
history, family separation and the suitability of the proposed benchmark.
Their JSON notes contain a nonempty `assessment` and an array
`overlap_dispositions`. An approval explains each `flagged_pairs` entry in
screen order. Each disposition contains `decision` and `rationale`. Use
`distinct` for a justified non-overlap and `overlap` for a duplicate. A
rejection can leave the array empty. The verifier requires distinct task
and family identities and resolved overlap flags for an approval.

```sh
uv run --locked graybench holdout-review-statement TARGET.json REVIEWER approve NOTES.json STATEMENT.json
ssh-keygen -Y sign -f REVIEWER_KEY -n graybench-holdout-review-v1@github.com STATEMENT.json
uv run --locked --extra dataset graybench holdout-review-verify PRIVATE_SPLIT.json CACHE PRIVATE_REPORT.json TARGET.json ALLOWED_SIGNERS \
  --development EXPOSED_TASKS.json \
  --review STATEMENT.json NOTES.json STATEMENT.json.sig \
  --review SECOND.json SECOND_NOTES.json SECOND.json.sig
```

The operator supplies a trusted reviewer policy. The verifier checks distinct
principals and public key fingerprints, excludes the declared authors from
the reviewer roles, and replays the split and screening report before accepting
any decision. Two valid approval signatures record the approvals under
that policy. Independence, release timing, oracle admission and readiness to
schedule the private cohort remain separate checks.
[OpenSSH detached signatures](https://man.openbsd.org/ssh-keygen)

To obtain external evidence of when the target existed, use its exact
bytes for a timestamp request and retain the original request, response,
and independently selected trust chain. An RFC 3161 request sends a digest
and nonce. The timing of actual comparison runs requires their separate
ledger and plan commitments. [Comparison timestamp procedure](comparison-preregistration.md)

Windows and Linux reproduced an identical target for the deliberately
renamed public fixture. A disposable Windows OpenSSH key recorded a
rejection, and verification rejected changed notes. A local test timestamp
authority verified the exact target and rejected a one-byte change. The
combined holdout, admission and ledger-signature regression passed all 30
tests on Windows. These checks used temporary keys and made zero model
requests. Independent review of an actual holdout remains open.
[Signed review verification](artifacts/holdout-review-smoke-2026-12-01.json)
