# Protected measured protocol conditions

Four named recipes bind the revised contracts to the exact pinned normal and
hard records. The normal prefixes retain their original imports. Native
reproduction uses the original prompts and checks.

| Task | Recipe | Checked behavior |
| --- | --- | --- |
| 52 | `qhe52-superdense-protocol-graph-v1` | Shared Bell preparation, sender-local encoding, a decoder for all four Bell states, and correct readout for all four messages |
| 64 | `qhe64-simon-period-distribution-graph-v1` | Complete reversible oracle action, the Simon collision promise, and exact readout for all 30 secrets of widths one through four |
| 67 | `qhe67-chsh-measurement-graph-v1` | Shared Bell preparation, two local observables, and the joint probability distribution for all four setting pairs |
| 91 | `qhe91-bell-measurement-instruction-graph-v1` | A bound instruction named `bell_instruction` with an explicit definition that prepares and measures the phi-plus Bell state |

The checker reconstructs the unitary action from graph-supported operations
and uses the circuit's intrinsic bit mapping to check terminal measurements.
Explicit plain gate and instruction definitions are expanded in operand
order. The checks permit equivalent operations, global phase, and
measurements interleaved with operations on disjoint wires. The numerical
comparison uses absolute tolerance `1e-10` and zero relative tolerance.

For superdense coding, the checker finds a Bell preparation followed by
encoding gates whose action is identity on the receiver. The decoder has to
map every Bell basis state to its own message, even when called for a
single message. For CHSH, the contract freezes the rotation convention used
by the pinned reference. After Bell preparation, each primitive has to act
as a product of local operations. The checker accepts different gates that
realize the prescribed observables, including product matrices. It compares
the joint probabilities with their analytic values, so shot noise cannot
change the verdict. [IBM superdense coding](https://quantum.cloud.ibm.com/learning/en/courses/general-formulation-of-quantum-information/purifications-and-fidelity/purifications) · [IBM CHSH game](https://quantum.cloud.ibm.com/learning/en/courses/basics-of-quantum-information/entanglement-in-action/chsh-game)

The pinned Simon prompt's literal XOR statement reduces to zero output, and
its shot-based check tests a single secret and checks only the parity of
observed samples. The revised contract specifies the standard Simon
collision promise, including an injective oracle for the zero secret.
The checker removes the outer input Hadamards algebraically, verifies the
oracle transformation on every input and target basis state, and checks that
the exact input-register outcomes are uniform on the allowed set. Register
`c` defines the readout order, even when the circuit's classical bits were
allocated in a different order. [IBM Simon's algorithm](https://quantum.cloud.ibm.com/learning/en/courses/fundamentals-of-quantum-algorithms/quantum-query-algorithms/simon-algorithm)

## Offline verification

Separate local production candidate and judge processes accepted 30 correct
controls and rejected 12 wrong controls, including exact pinned completions
for all eight records. The original checks accepted eight of the wrong
controls and rejected or raised an error on 12 equivalent implementations.
The focused regression passed 176 tests. The largest cumulative outputs,
including worker startup and standard error, were 413,552 bytes for the
candidate and 19,536 bytes for the judge
under the declared 1 MiB limit per process. All controls used trusted
fixture programs on Python 3.12.14 and Qiskit 2.4.2. Docker isolation and
independent admission remain open.

The offline roster binds 79 of 143 offline tasks in each suite, with 64
pending and zero invalid conditions. Each full suite also includes eight
external tasks. The frozen 158-slot development campaign passed ledger
verification before generation. All 150 previously configured provider
paths and request bodies matched their prior values. These checks used
zero model requests. [Development condition map](../../engine/examples/qhe-protected-development-conditions.json)

- Engine source digest `293d63a0eecf8aa546bd3ba10f0b6c23f09c814050b4acaf2b068a2341dcd669`
- Worker control plan SHA-256 `19fa2350f967e6c9666bd810cd02976cf6a3d9b4af78c5e8727f0fb50bbb9698`
- Worker control report SHA-256 `cba0ab4321fec650bd4975245df5f7fbe82ef8cb957052ed0300d44799c61676`
- Normal roster SHA-256 `986b709f3ebbd3520d24315058a30620f319fb1efef36a5bda7a6c331d954226`
- Hard roster SHA-256 `2312066440ab5584d4a2f92269b011260d90a9246c376994a828d641c0109f06`
