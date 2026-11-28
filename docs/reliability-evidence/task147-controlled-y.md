# Task 147 circuit preservation and controlled-Y action

Both pinned tests accept a six-qubit circuit prebuilt for their single input.
The same implementation fails to preserve a valid input with X on spectator
qubit 5. The earlier probe reproduced the false pass with the pinned native
tests. [Pinned oracle evidence](task147-input-oracle-review.md)

The separate `qhe147-controlled-y-graph-v1` recipe freezes the exact normal and
hard source records. Both revised prompts specify a numeric unitary
QuantumCircuit on five through seven qubits, with no classical bits or unbound
parameters. Its result must implement the original circuit followed by Pauli Y
on qubit 4 when qubits 0 through 3 are all one. Both mutation and copying are
allowed. The original input circuit's global phase is preserved because this
condition compares the full operator. [Qiskit bit ordering](https://quantum.cloud.ibm.com/docs/en/guides/bit-ordering) · [Qiskit 2.4 YGate](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.library.YGate)

Before each call, the judge obtains the input operator in Qiskit 2.4.2 and
applies the Pauli-Y action directly to its basis rows. Rows with all four
control bits set exchange their target-bit partners and acquire the appropriate
complex phase. The other rows stay fixed. The expected matrix is complete
before the candidate sees the input. The judge compares all entries with
absolute tolerance 1e-10 and zero relative tolerance. It accepts equivalent
decompositions and checks the result type, width, absence of classical bits and
parameters, and finite operator entries.

| Checked behavior | Cases and controls |
| --- | --- |
| Preserve the actual input, including spectators | The historical input, a different six-qubit circuit with X on qubit 5, split registers, and seven-qubit entangling inputs. The fixed-answer and same-width input-discarding controls fail. |
| Append the correct operation on the requested operands | Widths five, six and seven appear repeatedly. Empty circuits isolate the gate itself. The reversed-order, wrong-control and controlled-X answers fail. |
| Preserve the phases of active and inactive branches | Noncommuting gates and nonzero original global phases exercise the full matrix. A controlled RY of pi and an extra overall phase both fail. |
| Accept alternative implementations | Direct controlled Y, S-dagger and S conjugation of controlled X, a copied circuit, and nested gate definitions pass. |

The graph check establishes the action of the decoded return value. The eight
inputs do not exhaust the unitary circuit domain. Runtime qualification,
broader resource calibration and independent admission remain pending. This
condition publishes no model score.

## Verification

For each suite, four correct implementations passed across the graph transport,
and 13 incorrect implementations failed the trusted operator check. The
production judge and candidate workers also ran as separate Windows processes
with Python 3.12.14 and Qiskit 2.4.2. Both correct controls completed all
eight inputs for each suite. The fixed circuit failed at the second input
(`spectator-x`) and the controlled RY failed on the first. The script captured
all 38 calls across the eight runs and made zero model API requests. These
process runs exercise the production messages and checker outside Docker.

The local evidence is under `outputs/task147-controlled-y-host-20261128-confirmed/`
in the calling workspace.

| Artifact | SHA-256 |
| --- | --- |
| `plan.json` | `6fa044062eefa58720b6e7f2957324e12e621f64578b71a0b5bab931dbbbdb09` |
| `report.json` | `21ecca8d31d569c4d6453cf6caa0d2d028ceb65f47a65e92d46bad16b6a12c3c` |

## Run the development setup

From `engine/`, with the pinned cache and an inspected evaluator image ID:

```sh
uv run --locked --extra dataset graybench campaign-plan MODEL.json CACHE SETUP.json \
  --name task147-development --image sha256:IMAGE_ID \
  --evaluation-recipe qhe147-controlled-y-graph-v1 \
  --task normal/qiskitHumanEval/147 --task hard/qiskitHumanEval/147
uv run --locked --extra dataset graybench campaign-create SETUP.json CACHE RUN.sqlite
uv run --locked graybench verify-ledger RUN.sqlite
```

The local CLI proof froze exactly two slots and verified the new ledger before
generation.
