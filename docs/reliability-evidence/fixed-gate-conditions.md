# Protected fixed-gate checks for Tasks 4 and 57–60

These conditions apply to the exact pinned normal and hard source tasks.
Each candidate returns a numeric two-qubit Qiskit circuit. The public contract
states the action, legal gate basis, qubit order, phase convention and resource
limits before the request is sent.

| Task | Condition | Checked action and gate rule |
| --- | --- | --- |
| 4 | `qhe4-matrix-unitary-graph-v1` | The given four-by-four matrix as one two-qubit `UnitaryGate` |
| 57 | `qhe57-swap-cx-graph-v1` | SWAP using CX gates |
| 58 | `qhe58-ch-cx-ry-graph-v1` | Controlled-H with qubit 0 controlling 1, using CX and RY |
| 59 | `qhe59-cz-cx-h-graph-v1` | Controlled-Z using CX and H |
| 60 | `qhe60-cy-one-cx-graph-v1` | Controlled-Y with qubit 0 controlling 1, using exactly one CX and numeric one-qubit gates |

The pinned Task 4 test compares only the complete operator and accepts an
equivalent CX and X circuit. The pinned Tasks 57–59 tests require exact
operation counts. In all three cases, an identity pair of CX gates preserves
the action and the requested basis. The pinned Task 60 test asks whether CX
appears at least once and accepts three CX gates with the right action.
The original task records and outcomes remain available for native
reproduction.

## Structure and full operator

The trusted checker expands explicit circuit definitions on plain Qiskit
`Gate` and `Instruction` wrappers. It maps every inner wire through the
wrapper's supplied operands. The gate rule applies after expansion. The
contract allows barriers and overall numeric phase, up to eight nested
wrapper levels, and 256 instructions including wrappers and barriers. The
graph uses a 1 MiB message, state and process output limit.

The checker computes trusted operators for the verified primitive gates and
composes them in the submitted order. The target matrix comes independently
from a basis permutation for Tasks 4 and 57, and from
\(I\otimes\lvert0\rangle\langle0\rvert +
U\otimes\lvert1\rangle\langle1\rvert\) for Tasks 58–60. It compares all
complex matrix entries after alignment by one overall phase, at absolute
tolerance \(10^{-10}\). That distinguishes a conditional phase error from
a physically equivalent global phase. [Qiskit SWAP](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.library.SwapGate),
[controlled-H](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.library.CHGate),
[controlled-Z](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.library.CZGate),
and [controlled-Y](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.library.CYGate).

Task 60 supports standard one-qubit gates, an explicit `UnitaryGate` for any
finite unitary two-by-two matrix, and `PauliGate`. The graph validates the
Pauli label in the retained gate and in its instruction parameters.
[Qiskit PauliGate](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.library.PauliGate).

These versioned development conditions retain the exact source task,
public contract, private checker and graph resource settings in the campaign
identity. Real container verification and independent task admission are
pending.

## Local verification

Python 3.12.14 and Qiskit 2.4.2 were used for 40 authored controls over the
separate production graph workers on Windows. All 26 valid controls passed
and all 14 invalid controls failed. Thirty controls also ran against the
pinned test bodies in a local process. Ten verdicts changed for the stated
gate rules, six for valid redundant CX pairs and four for disallowed gate
structures with the expected action. The controls made zero model requests.

- Plan SHA-256 `ff3f0f505857ef464e3334753875a8ac76435af88ce479be2365ec00f1bead61`
- Report SHA-256 `631e9a09b633c8463bcb5137983f5873ae88980f05ed319dac274174abd09b6e`
- Engine source `4fa49e2c563155731f4138109335abcf6aa706ef440e79c20e5ae82338af5d63`

The two offline roster audits each found 43 configured conditions among
143 offline tasks, with 100 pending and zero invalid conditions.
