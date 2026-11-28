# Task 148 logical SWAP routing

Both pinned tests accepted a circuit with a gate moved to a different logical
wire. Connectivity and operation counts alone left this change undetected.
The preserved diagnostic used the exact original tests. [Pinned Task 148 evidence](task148-routing-oracle-review.md)

The separate `qhe148-logical-routing-graph-v1` condition takes a Qiskit 2.4.2
circuit and a directed coupling edge list. Both public variants disclose
the same two-to-seven-qubit domain, supported standard gates, input size,
output limit and identity starting placement. The edge list replaces the
public backend argument for this condition. It describes abstract connectivity
without a live IBM backend. CX requires the directed control-to-target edge.
SWAP, CZ and CP may use either orientation of a linked pair. Qiskit's coupling
map defines the directed convention for CX. [Qiskit 2.4 CouplingMap](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.transpiler.CouplingMap)

The judge freezes the logical gate sequence, parameters, original operator
and edges before the candidate call. It traces the decoded circuit in the
intrinsic wire order, exchanges the logical occupants at every valid SWAP,
and matches each original gate after mapping its physical operands back to
logical wires. Independent gates can change their relative order. Each
logical wire keeps its original order. Equivalent operand order is allowed
for CZ and CP.

The judge also reindexes every output row of the physical operator according
to the inferred final placement and compares it with the original operator.
The input columns keep identity ordering. This covers relative and global
phase at absolute tolerance `1e-10` and zero relative tolerance. The circuit
can finish with any valid placement. The checker ignores layout metadata
when building the operator and derives the placement from the emitted
SWAPs. [Qiskit Operator.from_circuit](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.quantum_info.Operator#from_circuit)

The 11 inputs include an empty circuit with nonzero phase, a one-way edge, the
spectator-wire example, a bidirectional line, a ring, a star, split registers
and a seven-qubit circuit at the 16-gate input limit. The supported input gates
are H, X, S, SX, RX, RY, RZ, CX, CZ and CP. Input SWAPs, free parameters,
classical bits and disconnected maps are outside this development condition.
There is no minimum-SWAP requirement.

## Verification

Five correct controls per suite crossed the graph transport for all 11 inputs.
They included routing with persistent placement, restoring placement after a
gate, scheduling disjoint gates in a different order, an independent
shortest-path implementation, and an answer carrying extra layout metadata.
Eleven incorrect controls per suite were rejected. The controls cover changed
wires, illegal links, wrong CX direction, altered parameters, omitted or extra
gates, changed same-wire order, changed phase, and attempts to rely on edits to
the supplied map. A separate check exercised the same gate trace without the
returned circuit's public bit lookup.

The production judge and candidate workers ran as separate local Windows
processes with Python 3.12.14 and Qiskit 2.4.2. Three correct controls passed
all 11 inputs per suite. The wrong direction and wrong spectator wire failed
on their respective inputs. The 10 runs captured 76 calls and made zero model
API requests. These runs exercised the worker messages outside Docker.

The local evidence is under `outputs/task148-routing-host-20261128-confirmed/`
in the calling workspace.

| Artifact | SHA-256 |
| --- | --- |
| `plan.json` | `0532a92806d11249fea1c8206e18dec0b24e6b366167053df33eb33d1b5952fc` |
| `report.json` | `4cbcefb8d85b79ac1ace105b6e59a73859a9cca79c56dbe914ea20db8aadaad6` |

## Run the development setup

From `engine/`, with the pinned cache and an inspected immutable image ID:

```sh
uv run --locked --extra dataset graybench campaign-plan MODEL.json CACHE SETUP.json \
  --name task148-development --image sha256:IMAGE_ID \
  --evaluation-recipe qhe148-logical-routing-graph-v1 \
  --task normal/qiskitHumanEval/148 --task hard/qiskitHumanEval/148
uv run --locked --extra dataset graybench campaign-create SETUP.json CACHE RUN.sqlite
uv run --locked graybench verify-ledger RUN.sqlite
```

The local CLI verification froze two slots and validated the ledger before
generation.

The condition checks each decoded output circuit in the declared graph
interface. The authored inputs cover selected cases across the public domain.
Container isolation, broader resource calibration and independent task
admission are still pending.
