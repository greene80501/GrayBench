# Task 14 protected sampling request

`qhe14-bell-sampling-request-graph-v1` is a development condition for both
pinned Qiskit HumanEval suites. The original Task 14 asks the generated function
to perform level-1 transpilation and local Aer Sampler execution, then return
100 individual measurement results. Its original test accepts a two-item list.
The original prompt, check and scores retain their native condition.

The protected revision gives the task a different public interface. The answer
returns an unmeasured two-qubit Qiskit circuit, integer level 1 and integer 100
shots. The private check validates the decoded preparation and owns the actual
transpilation and sampler calls. A list of invented bitstrings cannot satisfy
the request. The candidate's ability to call SDK sampling methods is part of
the native task rather than this revised condition.

| Public requirement | Judge check |
| --- | --- |
| Integer optimization level 1 and 100 shots | Require both values and forward them to the trusted pass manager and Sampler. |
| Numerically unitary circuit preparing phi-plus | Check each effective gate and expanded generic composite, then compare the full prepared density to the literal Bell density. Its off-diagonal entries separate phi-plus from phi-minus. |
| Valid equivalent preparations | Accept global phase and alternate correct gates. Bound gate expansion and graph data as disclosed in the prompt. |
| Two measured qubits and 100 individual shot strings | Append measurements to a fresh judge-owned register, run pinned local Aer, and require exactly 100 two-bit strings in phi-plus support. Either ideal outcome may occur in every shot. An unexpected trusted sampler result or error is an infrastructure outcome. |

The [pre-execution plan](plan.json) binds the original and revised task
identities, private checks, authored control text, graph limits, engine source,
runtime executable hash and manifest for the historical image target.
The [report](report.json) contains all 56 observed trials. In each of normal
and hard, five valid controls and nine wrong controls ran both directly and
after a graph-v4 delta round trip. All 20 positive trials passed and all 36
negative trials failed. No trial was unsupported or had a runtime error.

Valid controls included role reversal and global phase, an explicit unitary
matrix, allowed composite preparation, and a quantum register named `meas`.
The judge creates its own measurement register, so that name has no effect.
The wrong controls include the relative-phase and different-support Bell states,
a product state, measurements in the preparation, wrong optimization and shot
counts, a plausible fabricated list, and compensating nonunitary gates.

All ten direct and graph-transferred positive pairs matched in the exact order
of their 100 samples on this host. The explicit unitary produced a different
sequence than the ordinary gates despite preparing the same state and using
the same seeds. The check accepts both. The full ordered arrays are saved in
the report.

Run the [control script](../../task14_sampling_controls.py) from `engine/`
with the locked engine dependencies and a separate pinned sampling interpreter.
The plan is written before execution to a new directory.

```sh
python ../docs/reliability-evidence/task14_sampling_controls.py CACHE SAMPLER_PYTHON NEW_OUTPUT
python ../docs/reliability-evidence/artifacts/task14-protected-sampling-2026-11-28/verify.py CACHE SAMPLER_PYTHON
```

The verifier checks the published report against the full planned roster and
reconstructs the plan on the capture host. Its exact-plan check includes the
raw interpreter and root requirements lock bytes. The published plan records
the capture checkout's line endings. Verification never resamples or retests
the Bell preparations.

To create a development campaign, replace the paths and image placeholder
with a model specification, verified cache and immutable evaluator image ID:

```sh
graybench campaign-plan MODEL.json CACHE SETUP.json --name task14-development \
  --image sha256:IMAGE_ID --evaluation-recipe qhe14-bell-sampling-request-graph-v1 \
  --task normal/qiskitHumanEval/14 --task hard/qiskitHumanEval/14
graybench campaign-create SETUP.json CACHE RUN.sqlite
graybench verify-ledger RUN.sqlite
```

The offline CLI check planned the two tasks, created the ledger and verified
its row bindings and event chain without generating or judging answers.

The host used Python 3.12.14, Qiskit 2.4.2, Aer 0.17.0 and Runtime 0.45.0.
These are trusted authored controls on one Windows machine. The experiment
exercised a local graph exchange and actual local Aer. It did not run the
isolated Docker containers or score model answers. Current live graph judgments
retain the trusted verdict and manifest; the host study separately retains
raw samples. Complete live sampler evidence, isolated resource and encoder
qualification, and independent task admission remain pending.

The final offline engine suite passed 1,897 tests, with 297 skips and 48
Qiskit deprecation warnings. All 23 focused tests passed, including the real
host Aer run and the exact graph worker entry point regression. Read-only
review also confirmed the trusted worker on local graph replays. The
[verification record](verification.json) identifies the test logs and scope.
