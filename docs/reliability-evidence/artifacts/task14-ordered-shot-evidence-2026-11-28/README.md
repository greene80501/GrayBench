# Ordered shot evidence for protected Task 14

Choose `qhe14-bell-sampling-request-graph-v2` to require the exact ordered
100-shot result from the trusted judge. It uses the same public request,
reference and check as [v1](../task14-protected-sampling-2026-11-28/README.md).
Both recipes remain selectable and their judge identities differ. The native
track still runs the original Qiskit HumanEval task.

The worker captures the private check's return. The model still submits a
circuit, shot count and optimization level. The host accepts a passing v2
terminal message only with one recorded graph call, an exception-free reply,
and 100 ordered `00` or `11` strings. Ordering, terminal bytes and digests
are retained with the judgment. The ledger and report verifier check the
same policy against the planned task, answer and judge. A failed preparation
has a trusted failure record without a sample list. A parseable terminal
message rejected by the observation policy remains available as unscored
infrastructure evidence with checked bytes.

The [exported judgments](report.json) come from four ledger-backed host
controls. Normal and hard each passed the canonical Bell preparation and
rejected the wrong relative phase. The two passing records contain 100 shots
each, in the same order as the corresponding ordinary v1 graph control on
this host. The controls used the actual staged graph judge in a separate Windows
process, a graph response produced from authored data, and pinned Aer
0.17.0 with Qiskit 2.4.2 and IBM Runtime 0.45.0 on Python 3.12.14.
The image ID in the controls is a fixture. Docker and provider generation
were outside this experiment.

From `engine/`, run the saved evidence verifier with a pinned cache:

```sh
python ../docs/reliability-evidence/artifacts/task14-ordered-shot-evidence-2026-11-28/verify.py CACHE
```

It reconstructs the expected task, campaign and request identities, verifies
all four archived judgments, and checks their captured terminal and transcript
data. It needs the matching engine source and performs no sampling.
The original SQLite ledgers were also independently reopened read-only and
verified. This evidence demonstrates local capture and replay. Isolated worker
qualification, external authenticity and independent task admission remain
pending.

The offline CLI check also planned the two v2 tasks and created and verified a
ledger without requesting model answers. A temporary copy of the exported
report with one changed but otherwise valid bitstring was rejected by replay.

The final offline engine suite passed 1,922 tests, with 297 skips and 48
Qiskit deprecation warnings. The focused regression passed 100 tests with six
Docker-only skips. All four staged worker controls ran in both suites of
tests. The [verification record](verification.json) retains the test scopes
and raw local log identities.
