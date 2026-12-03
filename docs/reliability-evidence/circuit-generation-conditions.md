# Reproducible circuit generation

These protected development recipes bind the exact normal and hard
Qiskit HumanEval records. The native track keeps the original prompts
and checkers. [Qiskit HumanEval dataset](https://github.com/qiskit-community/qiskit-human-eval)

| Task | Public contract and trusted comparison |
| --- | --- |
| 45 | Supply the seed. Compare all entries of the signed Clifford tableau at multiple widths and seeds. |
| 46 | Compare the seeded binary matrix, then derive its permutation over every computational basis input using arithmetic modulo two. Compare the circuit definition to that permutation up to global phase. |
| 93 | Keep seed 1234 and vary qubit width. Compare the full synthesized operator to the action of the seeded Clifford. Accept equivalent gate decompositions. |
| 127 | Keep seed 17 as the default and exercise other supplied seeds. Compare seeded gate classes, per-wire sequence, parameters, operands, and action. Require terminal same-index measurements on all four qubits. Ignore barrier placement and measurement order. |

The conditions use Qiskit 2.4.2. Tasks 45, 46 and 93 cover all widths
from one through six. Task 127 uses the documented depth argument of
three for the generator before measurements. The judge computes
expected values independently of candidate execution. The tests and
reference bodies stay inside the judge. The numeric tolerance and
resource limits are part of each public contract.
[Clifford generation](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/quantum_info) ·
[Synthesis](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/synthesis) ·
[Random circuit generation](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/circuit_random)

## Verification

The candidate and trusted worker ran in separate local processes using
Python 3.12.14, Qiskit 2.4.2 and NumPy 2.2.4. They accepted 16 authored
references or equivalent solutions and rejected 16 authored incorrect
answers. Verification matched all 128 exchanges to their recorded
control outcomes and transcript hashes. The largest transcript was
136,603 bytes. The runs made zero model requests.
The focused regression passed 143 tests and skipped two that require
pinned Docker images.

The original checks accepted all eight original references and eight
limited controls across both suites. The limited controls were identity
Clifford and linear maps, a synthesis fixed at six qubits, and a
generator fixed at the original seed. The revised Task 93 check
accepts a different circuit representation with an equivalent operator.
The revised Task 127 check accepts independent gate reordering and
measuring the same qubit-to-bit pairs in reverse order.

| Local evidence | SHA-256 |
| --- | --- |
| Control plan | `c38f2832e4cfde685f87045460638d08cc7249e90417c2c1785bdfd4b9f3928a` |
| Protected verdicts | `2b5e4d89a857ed6ef7ddf2ba0d49b8580cf792c91b6677812c0f247f3c5fa529` |
| Original verdicts | `db3caf587746f92c2f174dfb4f36116a54caf69e28493f19f31861ef85ba3056` |

The frozen roster includes 99 of 143 offline tasks per suite. The
198-slot campaign ledger passed integrity and row verification. The
eight added slots changed none of the 190 existing provider paths or
request bodies. Docker isolation and release admission remain pending.
[Development condition map](../../engine/examples/qhe-protected-development-conditions.json)
