# Task 145 inverse Fourier action

The pinned normal and hard checks catch their own assertion about a
zero-qubit result. A candidate can return one qubit at that width and
still pass both. The earlier [oracle review](task145-zero-width-oracle-review.md)
retains the exact pinned tests, controls and results.

`qhe145-inverse-qft-graph-v1` is a separate development condition. It
explicitly accepts integer widths from zero through ten. Width zero
requires a zero-qubit circuit. The prompt gives the inverse sign,
least-significant-qubit ordering, and allowed global phase and entry
tolerance. Both suites retain their original completion or standalone
format. The normal header retains the pinned imports and definition.

The judge derives the complete target matrix from basis indices. It
obtains the actual matrix using Qiskit's `Operator` on the circuit
reconstructed from the candidate's graph. It verifies the number of
qubits, classical bits, parameter binding and finite entries before
comparing each entry with absolute tolerance `1e-10` and zero relative
tolerance after global phase alignment. It checks every declared width
and revisits widths zero and three after other calls. The convention
follows the inverse of Qiskit's documented QFT. [Qiskit QFT](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.1/qiskit.circuit.library.QFT)

Plan from `engine/` using the evaluator's immutable Docker image ID.

```powershell
uv run --locked --extra dataset graybench campaign-plan MODEL.json CACHE SETUP.json --name qft-development --image IMAGE_ID --evaluation-recipe qhe145-inverse-qft-graph-v1 --task normal/qiskitHumanEval/145 --task hard/qiskitHumanEval/145
```

On the Python 3.12 and Qiskit 2.4.2 host, the pinned QFT class, the inverse of a modern QFT gate,
and an elementary circuit with a global phase transfer through the
graph and pass the complete call sequence in both suites. Authored
controls expose wrong edge widths, forward action, missing swaps,
approximation, classical storage, reset and repeated-call errors.
Provider request tests check the public contract for all built-in adapters.

The isolated control command reserves 28 cases for both task variants
before running them. It declares six expected passes, 20 expected
semantic failures and two candidate errors from raising at width zero.

```powershell
uv run --locked --extra dataset python ../docs/reliability-evidence/matrix_semantics_controls.py --evaluation-recipe qhe145-inverse-qft-graph-v1 --cache CACHE --image IMAGE_ID --output NEW_LOG.jsonl
```

The retained graph has aggregate budgets of 512 KiB each for numeric
arrays and matrices. In fresh arenas, a dense complex128 Fourier gate
transferred at width seven. The equivalent width-eight gate exceeded
the numeric-array budget although its direct matrix was correct.
The graph runner treats unsupported encodings as unscored
outcomes. Isolated resource calibration, broader return compatibility
and independent task admission are still open. There are no model scores
from this condition.
