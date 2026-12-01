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

Some graph recipes support `"graph_call_exception_policy": "return-required-v1"`.
The example condition map selects it for tasks 27, 40, 45, 50, 74, 75, 76, 79,
85, 94, 95, 99, 110, 117, 120, 125 and 147 in both suites. Their trusted
checks consume the candidate's return value on every call. Under this
condition, an ordinary exception raised before the call returns is a
candidate error. A returned value outside the
graph schema remains unsupported. This option is bound into the condition
and judge digests. The public requests and the trusted test code are identical
across the two conditions.

The pinned sandbox checks covered both suites for all 17 recipes. Each
check accepted a valid reference answer, recorded a raised `AttributeError`
as a candidate error, and left a returned plain Python object unsupported.
Separate targeted replays resolved all 26 recorded GPT-4o mini Protected
Hard exception-transport errors and two Gemini 3.8 Flash errors as
candidate errors. These replays selected recorded transport errors for
diagnosis and have no cohort score.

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
