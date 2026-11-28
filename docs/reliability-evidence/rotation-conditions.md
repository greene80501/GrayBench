# Protected Qiskit rotation conditions

These graph recipes bind the pinned normal and hard task records and the
revised public contract before generation.

| Task | Recipe | Checked requirement |
| --- | --- | --- |
| 7 | `qhe7-symbolic-rx-graph-v1` | One RX whose angle equals the circuit's sole parameter named `theta` |
| 8 | `qhe8-bound-rx-graph-v1` | Symbolic RX when `value` is omitted or `None`, and numeric RX for six angles including zero and a negative angle |
| 13 | `qhe13-u-action-graph-v1` | Full complex action of U with all three angles equal to π/2, up to one global phase |
| 38 | `qhe38-controlled-rotation-graph-v1` | Ordered H, CRZ, H, CRY with the declared operands, closed controls and both angles checked over six inputs |

The checker compares symbolic parameters by Qiskit equality and numeric gate
angles at absolute tolerance `1e-12`. Task 13 compares the transported circuit
to the explicit U matrix at absolute tolerance `1e-10`. It accepts the
equivalent decomposition S†, H, S in circuit order. Task 38 uses qubit indices
in circuit order, independent of register names.
[Qiskit parameter expression](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.ParameterExpression),
[U matrix](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.library.UGate),
[controlled RZ](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.library.CRZGate)
and [controlled RY](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.library.CRYGate).

The public contract permits barriers, numeric global phase and explicit
`Gate` and `Instruction` wrappers. The trusted checker expands their
definitions by operand order and applies the declared circuit and graph
limits. The task prompt states the transport's depth, node, edge and
array and matrix storage caps. The normal and hard prompt formats remain
available for the selected extraction policy. Native reproduction retains
the pinned tests.

## Offline verification

In Python 3.12.14 and Qiskit 2.4.2, separate local candidate and trusted
graph processes accepted all 16 correct authored controls and rejected all
eight wrong controls. The pinned tests accepted an extra H in Task 7 and
hard-coded angles in Tasks 8 and 38 in both suites. The pinned Task 38 tests
also rejected a correct circuit with a different register name in both
suites. These were finite controls with zero model requests. Docker
isolation and independent task admission remain open.

Each v4 offline roster configured 51 of 143 tasks, with 92 pending and
zero invalid conditions. Each suite has eight additional external tasks.
The combined 102-task setup passed ledger verification before generation.
Provider paths and request bodies matched the previous 94-task setup for
every shared task. The final focused regression passed 250 tests.

- Engine source digest `5f7a82cd543db4cc193c1678a6309dd821fa02027adbbde9c9ed08620fd7aff7`
- Worker control plan SHA-256 `0ad0fe734acb31783c6199aad3a5c132823e195e816fdb6bfb054ccfbe379ca6`
- Worker control report SHA-256 `da0a84fc36f5e5bc7b98557a386734082535935a0e86255fd9b470e6acc0380f`
- Normal roster SHA-256 `bdad51c340d0439201223d43778ba119c96ab99799db3b0aa1094ab3008fea30`
- Hard roster SHA-256 `cf5ec9e9c4ca2e5835cd1405443a9d849749a43f5070fe38ad83d2c292ad96ee`
