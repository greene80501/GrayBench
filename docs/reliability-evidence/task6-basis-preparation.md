# Task 6 basis preparation

The pinned normal and hard tests each ask for five qubits once. On the pinned
Qiskit 2.4.2 host, a function that always returns a five-qubit circuit passed
both original tests and still returned five qubits when asked for two.
Both canonical solutions passed the original checks and returned two qubits
for that witness. The original tasks and checks remain available.

`qhe6-basis-preparation-graph-v1` is a separate development condition.
The normal version includes the original imports and function declaration.
The hard version describes the same required behavior and supplies the
function name and argument. Both disclose all of the following requirements.

| Requirement | Judge check |
| --- | --- |
| Return a circuit of the requested width, from 1 through 6 | Check every declared width and revisit two widths in the same candidate session. |
| Prepare computational basis index 1 from all zeroes | Construct the target projector independently with a 1 at density entry `[1, 1]` and zeros elsewhere. Qubit 0 is the least significant bit. |
| Produce a valid preparation circuit | Walk decoded instructions with their actual wire mapping. Check gate unitarity and Kraus trace preservation. Apply each Kraus term directly to the density matrix. |
| Accept equivalent constructions | Allow the declared unitary gates, reset, initialization, Kraus channels and barriers. Ignore global phase and names within the graph representation's bounds. |
| Declare the acceptance and resource bounds | The public task defines tolerance, composite expansion, retained graph and cumulative protocol output limits. The trusted process checks for Qiskit 2.4.2 before its first candidate call. |

The judge applies validated operations to its own density state, so a circuit
or composite definition named `reset` or `kraus` retains the meaning of its
operations. For a genuine Kraus channel, the judge verifies the sum of
`K†K` before applying the sum of `KρK†`. This supports six-qubit channels within
the declared bounds without forming a full superoperator. [Qiskit
DensityMatrix](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.quantum_info.DensityMatrix)

## Verification

Both suites ran 13 correct constructions through the retained graph across all
eight calls. Those include the pinned preparation operation, initialization,
phase and register-name alternatives, reversed composite operands, a registered
SDK circuit definition, a dense unitary and local and dense Kraus channels.
Ten wrong controls per suite were rejected. They exercise wrong width, wrong
basis ordering, a mixed output, invalid gate or channel data, and a failure on
a repeated input. Separate controls stopped before a candidate call under a
mismatched Qiskit version. All five built-in adapters rendered the declared
public prompt without the canonical solution or private checker.

The production judge and candidate Python workers were also exercised as
separate local processes on Windows with Python 3.12.14 and Qiskit 2.4.2.
Initialization and the circuit named `kraus` passed all eight calls in both
suites. The fixed-width answer failed on width one, and the wrong-endian
answer failed on width five. The captured plan and transcripts cover all
38 calls from the eight runs. The focused regression passed 98 tests with
19 skips. These controls required zero model API calls.

Local artifacts are retained under `outputs/` in the calling workspace.

| Artifact | SHA-256 |
| --- | --- |
| `task6-original-host-20261128.json` | `5977346fcaf4bcd5b71b64c77e0c2e126df672b1594d0ab7747596d76b092539` |
| `task6-basis-host-20261128-confirmed/plan.json` | `c50d150bd66e2101293edeac213b715552f31db4f8f5588aa206289c4520f862` |
| `task6-basis-host-20261128-confirmed/report.json` | `47b2f61a913d6da212e1d1dc7f87a395c75d107dcf8681ca8f85bbfc577d5551` |

Run from `engine/` with the pinned cache and evaluator image ID:

```sh
uv run --locked --extra dataset graybench campaign-plan MODEL.json CACHE SETUP.json \
  --name task6-development --image sha256:IMAGE_ID \
  --evaluation-recipe qhe6-basis-preparation-graph-v1 \
  --task normal/qiskitHumanEval/6 --task hard/qiskitHumanEval/6
uv run --locked --extra dataset graybench campaign-create SETUP.json CACHE RUN.sqlite
uv run --locked graybench verify-ledger RUN.sqlite
```

The local smoke check froze two samples and verified the new ledger before
generation. Docker isolation, broader resource calibration and independent
task admission remain pending. This condition has no published model score.
