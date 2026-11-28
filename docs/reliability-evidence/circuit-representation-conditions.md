# Circuit DAGs and OpenQASM exports

These protected development conditions bind the exact normal and hard
Qiskit HumanEval records for Tasks 26, 27, 85 and 94. The native track
keeps the original prompts and checkers.
[Qiskit HumanEval dataset](https://github.com/qiskit-community/qiskit-human-eval)

| Task | Protected check |
| --- | --- |
| 26 | Verify the Bell state on wires 0 and 1, leave wire 2 untouched, and verify the optional terminal readout of qubit 0 into bit 0. |
| 27 | Verify the ordered Hadamard, closed CX and appended Hadamard on their specified wires. |
| 85 | Reimport OpenQASM 2 and compare register mappings, full unitary actions and directive placement across six distinct circuits. |
| 94 | Apply the same OpenQASM 3 comparisons and check branch actions for each classical assignment in a seventh circuit. |

The graph worker projects a supported DAG to ordered wires, register
memberships and bounded operation records. The trusted process rebuilds
the DAG from those checked fields. The projection supports numeric
standard gates, small finite unitary matrices, barriers and measurements.
It retains alias memberships and reconstructs dependencies from the
ordered operations. It is an immutable result value that omits original
node indices, metadata and mutable operation identity.
[Qiskit DAGCircuit](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.dagcircuit.DAGCircuit)

The export checker imports candidate text in memory and compares the
full operator between the ordered measurement, reset, barrier and
branch boundaries. It preserves barriers inside custom gate definitions.
A segment's overall phase is ignored. Relative phases and actions on
inputs other than the all-zero state are checked. It accepts equivalent
unitary decompositions inside the same boundaries, standard syntactic
variants and different formatting.

The OpenQASM 2 parser loads the built-in standard include with filesystem
search disabled. It admits the pinned exporter's `swap` spelling when the
standard include is present and the source has no `swap` declaration.
Other gate definitions are interpreted from their source. The OpenQASM 3
checker bounds the syntax tree and custom expansion before conversion,
then bounds the reconstructed operation traversal. It accepts classical
register equality written with an integer or a bounded bitstring, and
checks the configured standard gate modifiers and their operand counts.
[OpenQASM 2 API](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qasm2) ·
[OpenQASM 3 API](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qasm3)

## Verification

Production candidate and judge entry points ran in separate local
processes against the staged graph modules. The judge used Python
3.12.14, Qiskit 2.4.2, NumPy 2.2.4 and version 0.5.0 of both the
OpenQASM 3 parser and importer. Across both suites, the workers
accepted 16 authored references or equivalent implementations and
rejected 22 incorrect ones. All 100 exchanges matched their saved
transcripts. The largest transcript was 71,072 bytes. The runs made
zero model requests.
The focused regression passed 214 tests and skipped 31 that require
immutable Docker images.

The original local checks accepted eight original references and
eight limited controls. The controls used the wrong Bell pair,
acted on the spectator wire, changed the unitary while preserving
the tested zero-state output, or always returned the fixed Bell
program. The revised conditions rejected those cases. Equivalent
controls included a packed two-qubit Bell preparation, expanded
custom gates, QASM 3 control modifiers and bitstring predicates.

| Local evidence | SHA-256 |
| --- | --- |
| Control plan | `306d041f6f3a5d12ff11e363fa092c80d225b73416bdd3fb8da2cc82f333a66c` |
| Protected verdicts | `139d5c44decdf279215f184c1a7d98850d2101ca0a705e5338f22b4dcb419f7e` |
| Original verdicts | `493a163bc949bfd833ba27dcd5846c34830d0446ee74b5009f62e32a3e564f89` |

The frozen roster covers 112 of 143 offline tasks in each suite.
The 224-slot campaign ledger passed integrity and row verification
with zero generation attempts. All 216
existing provider request paths and bodies matched their prior bytes.
Docker isolation and release admission remain pending.
[Development condition map](../../engine/examples/qhe-protected-development-conditions.json)
