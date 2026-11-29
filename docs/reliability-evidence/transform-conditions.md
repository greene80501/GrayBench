# Circuit transformation, approximation, and Kyoto graph-state conditions

Tasks 76, 100 and 101 bind exact records from both Normal and Hard. The
protected checks use Python 3.12, Qiskit 2.4.2 and Qiskit IBM Runtime
0.45.0. The native track retains the upstream prompt and grader for each.

| Task | Protected check | Behavior the original grader accepted |
| --- | --- | --- |
| 76, replace Z | Exact H–X–H on each original wire. Preserve the controlled gates, order, parameters, classical destinations, and phase. | The rewrite reverses the operands of a retained CX. |
| 100, approximate one-qubit gates | H/T/Tdg basis, unchanged CX and CZ dependencies, and bounded error for each wire segment and the full operator. | The circuit adds a pair of CX gates that cancel. |
| 101, Kyoto graph state | The signed graph state in physical qubit order, checked by a stabilizer tableau. | One device edge is replaced with a different edge and all gate counts match. |

The Z condition has a circuit argument and returns the transformed
circuit. The candidate can apply its own pass inside its worker, and
the trusted checker grades the returned circuit data. It accepts
independent-instruction reorderings. Six fixtures cover repeated Z,
controlled gates, split registers, terminal readout, a circuit with no Z,
and an empty circuit. [Qiskit DAGCircuit substitution](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.3/qiskit.dagcircuit.DAGCircuit#substitute_node_with_dag)

The synthesis check uses eight fixed cases, including a bound
EfficientSU2 circuit, P and U gates, and a maximum-size input with 12 U
gates. The prompt states the trace-aligned spectral-norm tolerance of
0.10 and the 4,096-instruction output budget. The checker evaluates the
uninterrupted one-wire blocks as well as the full operation. Two opposite
phase gates can cancel across a CX and preserve the full operation while
changing the blocks. Small local errors can also accumulate past the full
operator bound. The reference combines adjacent one-qubit operations
before synthesis to limit that accumulation within the instruction budget.
[Qiskit Solovay–Kitaev parameters](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.transpiler.passes.SolovayKitaev)

The Kyoto check deduplicates the 144 physical connections and uses the
physical qubit index as the circuit index. It applies the inverse ideal
preparation to the submitted circuit. The resulting 127-qubit stabilizer
tableau must prepare zero on all qubits with positive stabilizer signs.
This verifies the state without constructing a dense statevector. A
second implementation passes using H–CX–H for each CZ and a phase
operation on the initial zero state. A wrong edge and a sign error each
fail. [Qiskit Clifford representation](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.quantum_info.Clifford)

## Verification

All 166 focused tests passed. In separate staged local processes,
12 correct controls passed and 32 incorrect controls failed across
144 exchanges. Each of the three documented wrong behaviors passed its
original grader in both suites. The Kyoto comparison used the same
circuit after decomposing the wrapper expected by the original grader.
The Z and synthesis comparisons used identical answer text.

The integrity-verified development ledger configured 138 of 143 offline
tasks per suite. It planned 276 slots and retained all 270 previous
provider request paths and bodies. It records zero generation attempts.
The worker checks made zero model requests. The Docker daemon was
unavailable during verification, and release admission remains open.

| Evidence | SHA-256 |
| --- | --- |
| Engine source identity | `d51ac2973aa9f76b1fd48dd0ecf702d55c21c4c5620106306052bf5ae75fd300` |
| Host plan | `82aa156acd5e7a103854df546a0bad461ac511b3d52b0d56b7763a57d55fb1fd` |
| Host report | `44379cf32f2f9919cf35aecd67e28c5725d045d108dc57f6f7df9eca802a5649` |
| Original-grader comparisons | `258dccc7d229230ebb01aa69d95de03be645e116f9234af0c4546ef7b7ab661d` |
| Focused JUnit report | `236cd64046c1b20cb876233a17cd9c17df0a764d12a0cd33afbc2aeffca52944` |
| Campaign setup file | `82027d8d9a6fc03ddfb49f7341428acabe9e7f95d3acce384ca5c6c32c1fe263` |
