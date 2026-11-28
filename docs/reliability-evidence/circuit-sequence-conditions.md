# Protected circuit sequence and action checks

The recipes bind the exact pinned normal and hard source records and their
revised public contracts before generation. The native track retains the
original tests.

| Task | Recipe | Checked requirement |
| --- | --- | --- |
| 44 | `qhe44-tensor-action-graph-v1` | Complete three-qubit action of CRY(0.2) tensor X in Qiskit wire order |
| 69 | `qhe69-controlled-s-sequence-graph-v1` | H, controlled-S, H, controlled-S dagger on the specified wires |
| 70 | `qhe70-fredkin-sequence-graph-v1` | H, Fredkin, H, controlled-S dagger with the specified control and targets |
| 71 | `qhe71-controlled-root-x-sequence-graph-v1` | H, controlled square-root X, H on the specified wires |
| 87 | `qhe87-delay-sequence-graph-v1` | H, a delay of exactly 100 backend time steps, H, all on the same wire |
| 130 | `qhe130-inverse-action-graph-v1` | Complete inverse action at every declared width from five through eight |

Tasks 44 and 130 use expected matrices constructed from tensor products and
basis permutations. They accept equivalent decompositions up to global
phase at absolute tolerance `1e-10`. Task 44 checks all input states,
including those where the control is active. Task 130 includes the idle
wires in the comparison. Its width ceiling bounds the full matrices.

The ordered conditions compare the action of each numeric gate in its
declared slot, with operands mapped to trusted wire order. This accepts
the equivalent phase gate in a controlled-S slot and either order of
Fredkin's swap targets. The delay slot requires a Qiskit `Delay` with
duration 100 and unit `dt`. The public contracts also state the supported
wrapper expansion and transport bounds. [Qiskit operators](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.quantum_info.Operator),
[Fredkin gate](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.library.CSwapGate),
and [delay units](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.Delay).

## Verification

Separate local graph processes on Python 3.12.14 and Qiskit 2.4.2 accepted
28 correct authored controls and rejected 12 wrong controls. The pinned
tests accepted all 12 wrong controls. They also rejected a correct
controlled-phase circuit for Task 69 and a correct renamed register for
Task 87 in both suites. The focused regression passed 292 tests. These
checks made zero model requests. Docker isolation and independent task
admission remain open.

Each offline roster configured 57 of 143 tasks, with 86 pending and zero
invalid conditions. Each suite also has eight external-service tasks.
The combined setup planned 114 slots and passed ledger verification
before generation. Provider paths and request bodies matched the previous
setup for all 102 shared tasks. The checked-in map reproduced the setup
byte for byte. [Development condition map](../../engine/examples/qhe-protected-development-conditions.json).

- Engine source digest `d945aed10f5f5a1a177602a8a0dcde4dcd5dedd9430268ceb811fcac185c23c5`
- Worker control plan SHA-256 `5e108301e48de3b23cda470169c4365032c6f5762cbf2acfbcc0b8177b44d23f`
- Worker control report SHA-256 `5cd51238369fe822bb2568b6df7a1818a266d70a2b42ef01944a9f8342fc00d9`
- Normal roster SHA-256 `454382052658a0e9b68387e8d1d361540e47ecf1d86033298deccb2511a29b14`
- Hard roster SHA-256 `9e498eea5126e0a38041e37ed7bb705ea929f7204170a1a41c2d52a81a55767f`
