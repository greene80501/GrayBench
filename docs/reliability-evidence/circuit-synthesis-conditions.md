# Circuit synthesis and fidelity conditions

Tasks 9, 77, 86, 112, 119 and 126 bind exact source records from each
Qiskit HumanEval suite to public development contracts. The native track
can score the original pinned prompts and graders. The protected track sends
typed values to a separate judge. It bounds graph and circuit expansion
without scoring a particular source-code spelling.

| Task | Protected check | Control accepted by the original grader |
| --- | --- | --- |
| 9 | Three EfficientSU2 layer actions across distinct parameter bindings and two full-width top-level barriers | Omits one entangling CX |
| 77 | Complete basis probability vector and any declared terminal readout | Leaks probability onto an unlisted basis state |
| 86 | LinearFunction wire groups, binary mappings, operations and complete collected circuit action | Returns identity linear blocks with the expected counts |
| 112 | Full ordered unitary and phase against direct Pauli exponentials | Handles only the original one-qubit Pauli sequence |
| 119 | All full-adder columns and clean-helper columns for half and fixed adders at widths one to three, under one common global phase | Adds an input-dependent phase to the half adder |
| 126 | Process fidelity against the trace formula over varied global and relative phases | Returns the constant 1.0 |

The public preparation contract permits arbitrary output phases, a complete
terminal readout in matching bit order, and whole-register Initialize.
When a decoded initializer provides both a reset-and-prepare definition and
native amplitude data, both must produce the same state up to global phase.
The trusted evaluator gives intrinsic gate matrices precedence over cached
definitions, as Qiskit does. This prevents contradictory gate records from
passing a check on their unused representation.

The fidelity revision accepts two angles. The original zero-argument task
always expects the same scalar. Adding a relative phase varies the expected
answer while keeping the global-phase invariance under test.

The judge fixes Qiskit at 2.4.2 and uses an absolute tolerance of 1e-10 with
zero relative tolerance. The SU2 and collection structure follows the
pinned library. The evolution and arithmetic expectations are computed
independently of the SDK synthesis routines.
[CollectLinearFunctions](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.transpiler.passes.CollectLinearFunctions) ·
[PauliEvolutionGate](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/qiskit.circuit.library.PauliEvolutionGate) ·
[CDKMRippleCarryAdder](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.library.CDKMRippleCarryAdder)

The Windows host rehearsal exposed that the trusted worker read the host
relay's UTF-8 JSON using the child process locale. The Qiskit EfficientSU2
constructor uses `θ` in parameter names, which changed the received
graph identity under a non-UTF-8 locale. The worker now reads bounded
UTF-8 bytes, with a locale-independent regression test.

See the [authored graph controls](../../engine/tests/test_circuit_synthesis_revisions.py)
and the [transport encoding regression](../../engine/tests/test_graph_transport_encoding.py).

## Verification

The focused regression passed 139 tests. Separate staged host processes
accepted 24 correct implementations and rejected 34 incorrect ones across
198 graph exchanges. The native source fixtures and one weak-check control
per task and suite all passed the pinned original graders. The protected
rehearsal used Python 3.12.14 and Qiskit 2.4.2.

The development condition map prepares 118 of 143 offline tasks per suite.
The verified 236-slot campaign preserved all 224 earlier provider request
paths and bodies. Its ledger contains zero generation attempts. Docker
isolation and publication admission require separate evidence.

| Evidence | SHA-256 |
| --- | --- |
| Engine source identity | `8f8457498fd827b47e9ba5331b4a8bfdda257a40c0fd041cd1d8b16a0ecaced0` |
| Host plan | `dd5d1834f5a37628dd459353b571b84e176a7260b4ad0c0db2e839f6a735243a` |
| Host report | `5b70e844637e749b0942c909f094f5cb65a0b63930e5f8c85781ed9c97b1a0b2` |
| Pinned original outcomes | `39f0ce42f0140d7bb1e1428256f05264a6904cb801cc93e68b4643e6e77b1ee6` |
| Campaign setup identity | `a7b08e09563d6d199879da1f71d78d5acd6300af6f9010f370d2fed615277587` |
