# Uniform and batch sampling

These four protected development conditions bind the exact normal and hard
Qiskit HumanEval task records. The original prompts and tests remain
available in the native reproduction track.
[Qiskit HumanEval dataset](https://github.com/qiskit-community/qiskit-human-eval)

| Task | Preparation verified before sampling | Sampler results decoded |
| --- | --- | --- |
| 34 | All four named Bell states, including the relative signs | Four single-PUB FakeAlgiers jobs, 1,024 shots each. Return the histogram for each name. |
| 47 | Equal probabilities for the two outcomes of a one-qubit circuit | One Aer PUB at each of 1, 20 and 2,000 shots. Return both named counts, including zero for an absent outcome. |
| 48 | Equal probabilities for all 256 outcomes of an eight-qubit circuit | One Aer PUB at each of 1, 10 and 257 shots. Return the unsigned integer values in shot order with duplicates retained. |
| 132 | Full action of the seed-17 three-qubit circuits at depth two | Two FakeManilaV2 jobs of three PUBs each, 1,024 shots per PUB. Return every histogram in job and PUB order. |

The judge reconstructs each validated circuit, adds same-index terminal
measurements, and sends it to the pinned local simulator. For Tasks 34
and 132, it uses Qiskit Runtime's local Batch interface around the fake
backend. This verifies local circuit grouping and results without a
cloud job or batch ID. The public task declares the simulation and
transpiler seeds, optimization level and runtime versions. The judge
manifest also binds the fake-backend snapshot hashes. The submitted
function gets the actual sampler result for
decoding. The required output is derived from those shots.
[IBM Quantum local mode](https://eu-de.quantum.cloud.ibm.com/docs/en/ibm-quantum-compute/local-testing-mode) ·
[Qiskit BitArray](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.primitives.BitArray)

An ideal sampler calibration at the same first shot count supplies
known basis outcomes and exercises the same job and PUB interface.
The trusted verdict retains every ordered shot grouped by run, job and
PUB, along with the associated graph exchange digests. Replay checks
all group sizes, bit widths, shot counts, the calibration outcomes and
the identities of the recorded exchanges. The circuit preparation is
graded independently of the finite sample frequencies.

On the pinned runtime, the two Task 132 jobs produced identical noisy
shot sequences with the same circuits and per-job seed. The calibration
gives all six PUBs distinct basis outcomes. It detects job or PUB
reordering even when the two seeded jobs agree.

## Verification

The two production worker entry points ran in separate local processes
with the graph modules staged from the container allowlist. The sampler
oracle source was present in the trusted task payload. The runs used
Python 3.12.14, Qiskit 2.4.2, Aer 0.17.0 and Runtime 0.45.0. They
accepted 16 authored references or equivalents and rejected 16
incorrect preparations or decoders. Replay and artifact verification
matched all 112 exchanges over 32 judgments. The largest transcript
was 148,737 bytes. The runs made zero model requests.
The focused regression passed 165 tests and skipped seven that require
pinned Docker images.

The pinned original tests accepted all eight original references in
the local comparison. The original Task 47 accepted a constant
balanced count, Task 48 accepted a list of zeros, and Task 132 accepted
two fixed histograms, in both suites. A changed Task 132 operator that
preserves the action on the initial zero state was rejected by the
complete operator comparison.

| Local evidence | SHA-256 |
| --- | --- |
| Control plan | `7e722335cc7810eb1420ca9aa1604dd387f2f6fb15dfecd0c5bf7f6e3e8711c8` |
| Protected verdicts | `aca6ca114b3d05afad2dae47d0180c87c8f399336c7430d96f14a95986557bee` |
| Original verdicts | `21b0b79869ec57e70387f0ebb01c8b442465286e5f9820f2a612e531f29d23af` |

The frozen roster includes 103 of 143 offline tasks in each suite. The
206-slot campaign ledger passed integrity and row verification with
zero generation attempts. All 198 existing provider paths and request
bodies matched their previous bytes. Docker isolation and release
admission remain pending.
[Development condition map](../../engine/examples/qhe-protected-development-conditions.json)
