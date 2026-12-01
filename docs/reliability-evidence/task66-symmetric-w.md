# Task66: symmetric W state and terminal measurements

## Separate public condition

The [original sampling diagnostic](task66-sampling-diagnostic.md) preserves the
pinned normal/hard prompts and checks. Under ideal independent shots, the private
count thresholds reject a correct equal-probability distribution about 0.77566%
of the time. The count assertions cannot distinguish relative-phase changes with
the same computational-basis probabilities. These are conditional arithmetic and
assertion observations, not an observed sampler failure rate or a full native
false pass. The original phase intent remains unadjudicated.

`qhe66-symmetric-w-measurement-graph-v1` is a new development condition. It
explicitly chooses the symmetric state
`(|001> + |010> + |100>)/sqrt(3)` in `|q2 q1 q0>` order, from initial `|000>`.
This phase choice is public before generation. It does not silently replace the
original task or make its scores comparable with the revised condition.

Return a plain three-qubit QuantumCircuit with three to 64 classical bits.
Prepare the target, then measure every qubit exactly once into distinct classical
bits in the computational basis. Measurement order, mapping, register names and
unused classical bits are unrestricted. No preparation operation may follow the
first measurement; barriers are allowed anywhere. Numeric unitary Gate
operations, Reset and Initialize are allowed before measurement. Classical
control, control flow, delays, unbound parameters, other channels and nonfinite
parameters/matrices are outside the contract.

Generic Gate, Instruction and ControlledGate effective definitions are expanded,
including nested terminal measurements. At most 16 active effective composite
definition levels below the returned circuit and 1024 visited instruction entries
are allowed. Composite entries count. A generic ControlledGate's effective
definition includes Qiskit's open-control X wrappers; these count too. Registered
SDK operations are evaluated as primitives, without counting their internal
synthesis definitions. These resource choices are stated in both public prompts;
the checker does not select a favorable gate sequence or constructor. The
[pinned ControlledGate implementation](https://raw.githubusercontent.com/Qiskit/qiskit/2.4.2/qiskit/circuit/controlledgate.py)
defines the effective open-control wrapper behavior used here.

The normal prompt retains its original imports, annotated no-argument signature
and function-completion format. Hard states the same requirement and requests a
standalone `w_state()` function. Exact pinned ancestry, including the canonical
answer and all task fields, is verified before revision. Only that ancestor or
the exact revision is accepted. Campaign preparation and restoration bind the
revised public request and judge before generation. Local inspection of all five
provider preparation paths excludes the exact private checker and reference
answer; it makes no API request or general disclosure guarantee.

## Independent target, SDK-dependent evolution

The state oracle checks all 64 complex density entries with absolute tolerance
`1e-10` and zero relative tolerance. The target vector has amplitudes `1/sqrt(3)`
at indices 1, 2 and 4. Its outer product therefore has `1/3` in the nine positions
whose row and column are both in `{1, 2, 4}`, and zero elsewhere. The checker
constructs those entries directly, without candidate equality or equivalence
methods. A coherent symmetric state passes up to an overall global phase;
incoherent populations alone are insufficient.

The checker separately expands and validates the measurement map, constructs a
preparation-only circuit from allowed operations, and asks the pinned SDK for its
density matrix. Gate unitarity is also checked at the same declared tolerance.
The [pinned DensityMatrix source](https://raw.githubusercontent.com/Qiskit/qiskit/2.4.2/qiskit/quantum_info/states/densitymatrix.py)
implements zero-state instruction evolution; the
[Initialize source](https://raw.githubusercontent.com/Qiskit/qiskit/2.4.2/qiskit/circuit/library/data_preparation/initializer.py)
uses reset followed by state preparation, so it is an allowed nonunitary
preparation instruction rather than a unitary Gate.
The independent target does not prove the SDK evolution or graph decoder correct.
Those dependencies still need independent qualification. No sampler executes,
and this condition does not test shot variability, hardware noise, transpilation
or execution on a quantum device.

Any correct construction is allowed, including the reference gate sequence,
direct amplitude preparation, a full Householder unitary, explicit composites
and initialization. A correct constant circuit is a legitimate answer to this
fixed no-argument problem. Constructor use, circuit minimality, native return
object provenance and sampling execution are explicitly unattested. Names,
labels and metadata are not scored, although transmitted data still has to fit
the public resource profile.

## Transport and evidence boundaries

The recipe freezes graph protocol 4, delta transport, individual calls, a 16 MiB
message/state limit, 100000 nodes/edges, 512 KiB array/matrix limits and graph depth
128. It uses the registered data-only Qiskit representation. No Python
deserialization or copied-value fallback is introduced by this revision. A
decoded QuantumCircuit category is not independent proof of the candidate's
actual native object identity or an honest candidate-side encoder.

The [original source-bound host bundle](artifacts/task66-symmetric-w-2026-10-07/README.md)
predeclares 84 trusted authored controls: 32 semantically correct alternatives and
52 violations across both suites. Direct host judgments agree with all declared
outcomes. Graph transfer supports 82 controls: 30 pass and 52 fail with the same
judgments. Both Initialize controls pass the mathematical checker but fail
encoding with `Retained Python operation requires another component codec`.
At that recorded source they remain correct controls and release blockers; they are not excluded,
rescored as incorrect, or replaced with another preparation method.

The newer [initialization transport bundle](artifacts/task66-initialize-transport-2026-10-07/README.md)
at engine source `cb27140691d9c4e5fbd794cc9d02bc701790d7eacb46ec06d42353a8dcc3181d`
supports all 84 controls, with 32 passes and 52 failures matching direct judgments.
Only the engine source changed in the predeclared plan: public task identities,
checker, case completions, scripts and resource limits are identical. The
[transport change](initialize-transport.md) preserves exact Initialize and
StatePreparation data and native insertion-time caches; it does not substitute
another construction. The earlier bundle remains unchanged and source-bound.

The diagnostic labels encoder WireError separately from an oracle result.
Decoder, transaction and protocol errors abort verification rather than becoming
an unsupported-representation observation. The exact replay claim covers the
declared projection: node-kind counts, resource-bound booleans, verdicts and
diagnostics. Raw envelopes, autogenerated SDK names and UUIDs are not retained
or replay-bound. Both arena sides run on the same trusted host and share captured
public anchors; this is not independent process or candidate-encoder qualification.

Sixty-five independent vector global phases pass the density arithmetic oracle.
All 128 single real/imaginary entry perturbations are rejected. Additional circuit
controls cover wrong relative phases, controlled base phases, open controls,
measurement violations and generic definition limits. Review found and corrected
a nesting off-by-one, a controlled-definition limit bypass and an overly broad
transport-error classification. These finite tests do not exhaust all correct
circuits, floating-point behavior or adversarial encoders.

The original host bundle retained all 84 authored cases for isolated replay
when an immutable image became available.

## Isolated controls against the frozen campaign judges

The [campaign audit](audit_w_state_controls.py) takes the two full offline
Protected setups and the coverage file from their private review packet. It
checks each Task 66 source, revised public prompt and judge manifest against
coverage. The frozen plan records the image, exact judge digests, expected
outcomes and all 84 authored completion hashes before the first container
starts. The audit asks for no model responses.

All 84 fresh-container judgments matched their declared outcomes. Each
suite accepted 16 correct alternatives and rejected 26 incorrect cases.
The verifier reconstructed the report from the log in a fresh process.
The isolated replay qualifies these controls against the two frozen judges.
Independent review and recipe task admission remain open.

| Public condition | Accepted controls | Rejected controls |
| --- | --- | --- |
| Three qubits and the symmetric W state, up to global phase | `amplitudes`, `householder`, `global-phase`, `wire-permutation` | `four-qubits`, `ghz`, `unequal-populations`, `relative-i`, `orthogonal-phases` |
| One terminal measurement per qubit into a distinct bit | `named-registers`, `nested-measurements`, `post-measure-barriers` | `missing-measurement`, `repeated-measurement`, `shared-classical-bit`, `identity-after-measurement` |
| Initialization, reset and bound unitary operations before measurement | `initialize`, `reset-prefix`, `bound-parameter` | `unbound`, `delay`, `reset-after-measurement` |
| Expanded generic definitions, with controlled phase and bounded instructions | `generic-gate`, `generic-instruction`, `controlled-0-phase-0`, `controlled-1-phase-0` | `controlled-0-phase-0.37`, `controlled-1-phase-0.37`, `controlled-instruction-bound`, `missing-definition` |

Run from the archived engine with its locked environment. Set `AUDIT` to
the linked script, `CACHE` to the pinned dataset cache and `OUT` to a fresh
existing evidence directory. Keep the private setup and coverage files with
the review packet. Retain the printed plan hash for both later commands.

```sh
uv run --locked --extra dataset --extra qiskit python "$AUDIT" plan \
  CACHE NORMAL_SETUP.json HARD_SETUP.json COVERAGE.json OUT
uv run --locked --extra dataset --extra qiskit python "$AUDIT" run \
  CACHE NORMAL_SETUP.json HARD_SETUP.json COVERAGE.json OUT --plan-sha256 PLAN_HASH
uv run --locked --extra dataset --extra qiskit python "$AUDIT" verify \
  CACHE NORMAL_SETUP.json HARD_SETUP.json COVERAGE.json OUT --plan-sha256 PLAN_HASH
```

The checker, transport and resource boundaries in this section describe the
Protected condition. The upstream Native test keeps its original sampling
behavior. [Native sampling diagnostic](task66-sampling-diagnostic.md)

| Evidence | SHA-256 |
| --- | --- |
| Frozen plan | `8ed0342aef5f47ee94676f65416ffa7399e66868509c84c7400dc9c252c044ce` |
| Isolated verdict log | `7acf0bc1a85dca123afe1ab61c002fa75df604865fabc78a4cf04fa758b10d7c` |
| Verified report | `938d949b9be57c3aef421b37023c39adefaba668b28cf968d516d8fdf28c6fd5` |
| Unsigned target for the two recipe cards | `e6a2bc48873b6b53399c3398707d8d13b9b8eb745eb70b5575587379904f6c72` |

Reviewers can use the [recipe assessment procedure](signed-admission-reviews.md#assess-recipe-tasks)
with the private recipe packet and isolated verdict log. The schema 1
target above records the recipe bindings in coverage. A new schema 2
target includes those bindings on the inventory cards. The [requirement map](task66-recipe-requirements.json)
links ten public clauses per suite to verified controls. The
[signing procedure](signed-admission-reviews.md#bind-isolated-verdicts-to-individual-requirements)
replays the map with the control log. Independent review remains open.
