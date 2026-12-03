# Explicit task conditions in one campaign

A strengthened Qiskit HumanEval campaign can select a different judge for
each pinned task. The condition file selects the cohort and makes each
assignment explicit. For example, a normal cohort can combine the protected
Bell-amplitude value contract with the basis-preparation circuit check.

```json
{
  "normal/qiskitHumanEval/2": {
    "recipe": "protected-value-v1",
    "oracle": "task2-two-qubit-phi-plus-amplitudes-v1",
    "case_execution": "shared_worker_v1"
  },
  "normal/qiskitHumanEval/6": {
    "recipe": "qhe6-basis-preparation-graph-v1"
  }
}
```

Use the corresponding `hard/` keys for the hard prompts. Set
`case_execution` to `fresh_container_per_case_v1` to select the protected
value runner that starts a new container for every case. Recipe entries
use their registered limits and semantics. Protected value entries must
name an oracle supported for the source task. Every selected task needs
one entry.

## Bind recipe evidence to the task and prompt

Each mixed recipe manifest records the digest of the pinned source task
and the digest of the public task record sent to the model. The router
derives both from the selected task, checks any digests supplied by the
recipe, and binds the same manifest to the plan and observed verdict.
A conflicting digest stops the operation. This includes extraction
failures that occur before a candidate runs.

The audit found missing fields on Tasks 0, 63, 113, 141, 149 and 150 in
both suites. All 262 recipe cards now bind both digests. The comparison
checked every trusted payload and public recipe prompt against the
prior frozen packet byte for byte. Windows and Linux rebuilt the same 12
packet files and reproduced the control plan.
[Recipe evidence receipt](artifacts/current-protected-review-2026-12-01/mixed-recipe-task-bindings.json)

Each of those 12 cards also ran its frozen positive and negative controls
in the pinned sandbox. All 12 references passed and all 12 negative
controls failed. Linux and Windows verified the task, public contract,
judge and expected outcome on every saved receipt.
[Isolated control receipt](artifacts/current-protected-review-2026-12-01/repaired-recipe-controls.json)

## Return requirements

Some graph recipes support `"graph_call_exception_policy": "return-required-v1"`.
The example condition map selects it for tasks 26, 27, 28, 30, 40, 45, 50, 51,
55, 74, 75, 76, 79, 85, 88, 94, 95, 99, 100, 102, 104, 110, 112, 117, 120,
121, 123, 125, 135 and 147 in both suites. Their trusted checks consume the candidate's
return value on every call. An ordinary exception raised before the call
returns is a candidate error. A returned value outside the graph schema
remains unsupported. This option is bound into the condition
and judge digests. The public requests and the trusted test code are identical
across the two conditions.

Tasks 11 and 103 select the version 2 recipes in the example condition map.
Those versions require a normal return from every call. Both recipe versions
use the same prompts and trusted checks. A frozen plan can still select the
earlier recipe versions explicitly.

For task 26, the trusted check calls the candidate once and verifies the
returned DAG. An exception prevents that check from succeeding in either
suite. The same rule applies to all answers for this condition, including
answers that raise exceptions whose metadata the graph channel cannot carry.

Tasks 28, 30 and 123 explicitly request a native Matplotlib Figure.
With `matplotlib-figure-v1`, the candidate worker checks that type before
encoding the return value. Returning an individual axis or a prebuilt
graph projection fails that public requirement. A real Figure, including a
subclass, proceeds to the codec, whose limits determine which figures can be
judged. The trusted checker evaluates the projected visual data and relies on
the worker for the native type observation.

For tasks 102 and 104, `graph_call_return_policy` also binds the exact
return types already checked by the backend-ranking oracle. A returned
pair must be a built-in tuple or list and its circuits must be in a
built-in dictionary. Task 102 also requires a built-in string for the
backend name. The judge records a failing verdict when any of these types
is wrong. The graph codec still processes the contents of a valid envelope.
For task 104 the trusted oracle continues to check the cost against the
pinned reference and accepts its existing integral types.

Pinned sandbox checks covered both suites for the 17 original recipes and
the five added recipes. The checks used valid references, raised exceptions
and returned objects without graph encodings. A targeted Protected Hard
replay resolved 26 saved GPT-4o mini responses as candidate errors. Another
replayed nine saved Gemini 3.8 Flash responses and recorded six candidate
errors and three failures of the exact backend-ranking return contract.
Both diagnostic replays used previously unresolved responses.

```sh
graybench campaign-plan MODEL.json CACHE SETUP.json --image sha256:IMAGE_ID \
  --name mixed-development --task-conditions CONDITIONS.json
graybench campaign-create SETUP.json CACHE RUN.sqlite
graybench campaign-run RUN.sqlite RUN_ID CACHE
graybench summary RUN.sqlite RUN_ID
graybench verify-ledger RUN.sqlite
```

The setup uses protocol 3.3 with bound judgments and a single dispatch for
each sample. The plan binds the exact pinned source, public task revision,
condition, prepared request and judge configuration. Generation receives the
public prompt under the selected model settings. Each judge applies its own
limits. The ledger retains the original child result and verification rules,
including protected value case receipts and captured circuit-judge evidence.
The protocol commits to the condition map by digest. Creation, summary and
offline ledger verification check the recorded map against that digest.
Planning and setup loading reject duplicate keys.
Paired model comparisons require the same condition map on both sides.

Use `--offline-suite` to require the whole 143-task offline population.
The roster audit can account for the entire pinned suite before planning.
[Whole offline populations](offline-mixed-populations.md)

The reference-control workflow supports both child judges in one guarded
run. Before and after checks use the same conditions as the scheduled
samples. See the [reference checks](campaign-sentinels.md).

The loopback regression selects Tasks 2 and 6 in normal and in hard. Each
run sends two requests to a local fixture, resumes after its first dispatch,
records the expected Bell pass and empty-circuit failure, and verifies an
exported ledger bundle. Both runs exercise the before/after reference gates
and the pre-dispatch runtime check. The tests substitute local process launch
for Docker and allow only the authored answers to execute. They use the
production graph workers and fresh-case value runner. The saved judgments
include the captured Task 6 checker message and Task 2 fresh-case receipts.

These are development cohorts. The fixture results establish the routing,
request boundary, durable evidence and reproducible summary for these
cases. Docker isolation, live model measurements and admission of the full
normal and hard cohorts remain pending.
