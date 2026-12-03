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

## Dense graph resource profile

The separate `qhe145-inverse-qft-wide-graph-v2` recipe uses the same
public contract and mathematical checker. Freezing the two profiles
on the same engine source produces identical prepared requests.
Its `dense-circuit-v1`
profile allows a 16 MiB extent for individual numeric arrays and
inline unitary matrices. Both graph endpoints validate the declared
profile. It permits 48 MiB each of aggregate array and matrix
storage, and a 64 MiB limit for an encoded frame, expanded graph,
and cumulative candidate output. Object-reference arrays keep their
512 KiB extent. The reader buffers pipe reads and still counts the
framed bytes against the cumulative limit.

The dense authored control uses a single complex128 unitary gate at
each positive width. It passes the complete 13-call sequence in both
suites through retained graph round-trips. The candidate response
envelopes used 59,737,053 bytes per suite. The largest frame was
44,749,892 bytes. The isolated control runner reserves 30 cases for
this profile, with the additional dense construction in each suite.

In a separate Windows host run, the production graph worker and trusted
checker communicated through local pipes. The hard control passed all
13 calls in 40.8 seconds using the production candidate output reader.
The worker sent 59,737,528 bytes including the startup messages. The
largest frame was 44,749,912 bytes.

Select the wider recipe when configuring a new campaign or invoking the
control runner. It has a distinct judge identity. Docker execution,
resource calibration across more constructions and hosts, and
independent task admission remain pending.
