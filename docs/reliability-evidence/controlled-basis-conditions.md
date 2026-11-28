# Protected gate basis and controlled action

The six named development recipes bind the exact normal and hard records.
Native reproduction uses the pinned task prompts and checks.

| Task | Recipe | Checked behavior |
| --- | --- | --- |
| 10 | `qhe10-xx-level-one-basis-graph-v1` | Complete X tensor X operator, the expanded single-qubit and closed-CX basis, and a trusted level-1 transpilation |
| 17 | `qhe17-exact-unrolled-basis-graph-v1` | Complete input operator on eight circuits of one to four qubits, with a direct six-gate output basis |
| 84 | `qhe84-controlled-unitary-action-graph-v1` | Identity with the control clear and any nontrivial target unitary with the control set |
| 89 | `qhe89-two-control-h-action-graph-v1` | Hadamard on qubit 2 exactly when qubits 0 and 1 are set |
| 90 | `qhe90-disjoint-control-composite-graph-v1` | X on qubit 1 and H on qubit 2 exactly when qubits 0 and 3 are set |
| 118 | `qhe118-c3sx-placement-action-graph-v1` | One actual top-level C3SX on the first four qubits and identity on all spectators |

The judge composes each operation from its native matrix or expands its
definition under the published instruction, depth, and classical operand
limits. Numeric comparisons use absolute tolerance `1e-10`. Each complete
operator may have one overall phase. Controlled blocks are formed directly
from ordered basis indices, so their relative phases, control conditions,
and target placement all affect the result. Standard native gate labels
can vary. [Qiskit bit ordering](https://quantum.cloud.ibm.com/docs/en/guides/bit-ordering) · [C3SXGate reference](https://quantum.cloud.ibm.com/docs/api/qiskit/qiskit.circuit.library.C3SXGate)

For Task 10, the judge creates a circuit from the verified operations and
runs the pinned level-1 pass manager with basis `u` and `cx` and seed 42.
It verifies that the compiled circuit has the specified basis and
retains the X tensor X action. Task 17 freezes each expected matrix before
passing its circuit to the candidate, including fixed-parameter inputs,
reordered composite operands, and an asymmetric dense unitary. Both copied
and in-place returns can satisfy the contract.
[Qiskit 2.4 circuit API](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.QuantumCircuit) · [Qiskit transpilation](https://quantum.cloud.ibm.com/docs/api/qiskit/compiler)

## Offline verification

The original tests accepted four incorrect constructions in both suites.
These used a two-qubit matrix with a CX name, cleared the circuit supplied
to the unroller, applied U3 unconditionally, or changed a C3SX spectator
qubit. The new tests also cover differently labeled native CX and C3SX
operations, invalid primitives in a wrapped definition, and small
nonunitary errors that accumulate in the active target block.

The focused regression passed 232 tests, including all 46 tests for the
new recipes. Separate local production workers
accepted 34 correct controls and rejected 18 wrong controls. Ten of the
accepted controls used the original task solutions. The largest cumulative
outputs were 50,869 bytes for the candidate and 70,612 bytes for the judge.
These controls used Python 3.12.14 and Qiskit 2.4.2. Docker isolation and
independent admission are open.

The v4 roster bound 89 of 143 offline tasks per suite, with 54 pending,
zero invalid conditions, and eight external tasks per full suite. The
178-slot plan passed ledger verification before generation. The paths
and bodies of all 166 earlier provider requests matched exactly. These
checks made zero model requests.
[Development condition map](../../engine/examples/qhe-protected-development-conditions.json)

- Engine source digest `e2525ca6fd7c7d1cfa18b97fd38d091c96e136ed06820ead935540d802397e7c`
- Worker control plan SHA-256 `bafbdb06f10e6c19f6640961a81f83dc3f3670a4af9c35341df1ec32a1aaaee0`
- Worker control report SHA-256 `dcf62e2bef1fe004cb274ff0c2e65c3ed73b61df600293bbf537f1b7a819ee63`
- Normal roster SHA-256 `a138fd7a815327bfb1c78a231145d4177cd709c81cf4344a2889c3070524dc69`
- Hard roster SHA-256 `02b5ff53ded159295e450d5d6e7881d879b18a024ccec7c4ec60b69f286b2d2f`
