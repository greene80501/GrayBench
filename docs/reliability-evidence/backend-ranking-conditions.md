# Backend instruction counts and QFT costs

The protected revisions of Tasks 102 and 104 bind the exact Normal
and Hard records and use the installed fake backends on Python 3.12,
Qiskit 2.4.2 and Qiskit IBM Runtime 0.45.0. The original graders remain
available through the native track.

Task 102 uses a Bell circuit and the level 0 preset by default. Task 104
uses the circuit returned by `synth_qft_full(4, do_swaps=True,
inverse=False)` and the level 3 preset. Both fix the transpiler seed at
1234. The QFT default names the precise circuit construction because
gate ordering can change the cost of compiling an equivalent operation.
The public condition also accepts a supplied circuit in the declared
domain. [Qiskit preset pass manager](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.transpiler.generate_preset_pass_manager)

| Default task | Device | Recomputed metric |
| --- | --- | ---: |
| 102, instruction count | FakeKyiv | 11 |
| 102, instruction count | FakeKyoto | 23 |
| 102, instruction count | FakeAuckland | 4 |
| 104, weighted cost | FakeOsaka | 193 |
| 104, weighted cost | FakeSherbrooke | 185 |
| 104, weighted cost | FakeBrisbane | 193 |

The exact upstream Task 104 reference returned 193 on the pinned runtime
for each suite. The original graders rejected it with their range of
189 to 191, and both accepted a function returning the constant 190.
The original Task 102 graders accepted the constant name
`fake_auckland`. The protected calls require the computed result and
the compiled circuit for each device.

The checker reads each circuit's intrinsic gate records and validates
the target operands, logical input mapping, and entire operator after
the initial and final layout permutations. The result is checked
against all three artifacts after their separate metrics agree with
the pinned preset. Task 102 accepts any tied minimizer. Task 104
accepts a Python or NumPy integer maximum. Five inputs include an
empty circuit, non-Clifford gates, split registers, and a 12-gate
case that expands to more than 512 physical instructions. The ranking
conditions use the 4,096-instruction graph limit per circuit.
[Qiskit Target](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.transpiler.Target)

## Verification

All 154 focused tests passed. Separate staged local workers accepted
eight correct controls and rejected 18 incorrect controls across 60
exchanges. The original-grader comparisons record four false
acceptances and two false rejections across the suites.

The integrity-verified development ledger configures 140 of 143
offline tasks per suite and plans 280 slots. All 276 earlier provider
request paths and bodies were retained. The ledger has zero generation
attempts, and the staged checks made zero model requests. The isolated
verification below covers the current plans.

| Evidence | SHA-256 |
| --- | --- |
| Engine source identity | `c476c36ecf83a7d4aaecc1f3ff21a7dcce2948b43a80af4db016f4a2c36c2d91` |
| Host plan | `bd19020dca84b15aaaf45a2a01a9bbee3ab05afbec9185b22127b4b356ce71fc` |
| Host report | `13a84819f593d920569a56c3af23241c14b5d2bdd1e94e7b382bb49b975910fe` |
| Default metrics | `a61ab1ec8850bdc0e0cc6b820d27c64baa7d3ebbd1817ff05ee6cbf17577ec47` |
| Original-grader comparisons | `e94896a856bb7104b4ce965e5ed089235dbd8b9aa3d1172e7da0bb403d874855` |
| Focused JUnit report | `0e7f5b25f395fa6ac42009325cfc347a4a6fdbe331ed7f488da3e087cef863ed` |
| Campaign setup file | `bc46b0599c8e3d70330d56af9b4749ddfe264a59df06d2412c0ed650a7ed09f6` |

### Isolated verification of the frozen December 1 plans

The current Protected plans route tasks 102 and 104 to these backend-ranking
judges in both suites. An isolated replay bound each control to the planned
public contract and judge digest. All 32 reservations matched their expected
verdicts. Eight reused an identical judge and candidate payload, so the run
executed 24 distinct isolated evaluations.

The revised references and transpilation alternatives passed. Controls that
returned a constant ranking, supplied incomplete or altered circuits, or
changed a cost failed. The verification made zero model requests.
Independent admission remains pending.
[Isolated control receipt](artifacts/current-protected-review-2026-12-01/backend-ranking-controls.json)

### Requirement links for independent review

The requirement map binds 16 public clauses on the four task cards to
isolated evidence. For task 102, it covers the returned pair, the winning
name, the complete backend dictionary and the pinned instruction metric.
For task 104, it covers the returned pair, maximum cost, complete backend
dictionary and preservation of logical action.

Four transpilation alternatives passed. All 18 wrong controls failed at
the intended check. The reviewer notes bind the exact control log, public
contract and judge identities. Windows and Linux rebuilt those notes byte
for byte. The verifier also rejected an attempt to cite a failed control
as a passing witness. Independent assessment remains pending.
[Requirement map](backend-ranking-recipe-requirements.json) ·
[Verification receipt](artifacts/current-protected-review-2026-12-01/backend-ranking-requirement-bindings.json)

### Native calibration on the same runtime

The two current Native plans matched all eight frozen controls for tasks
102 and 104. Their pinned tests also accepted all four additional constant
answers across the two suites. The exact Native verdicts therefore preserve
the original checkers' behavior on these controls. The Protected checkers
require compiled circuit artifacts and rejected the constant-only answers.
[Paired calibration receipt](artifacts/current-protected-review-2026-12-01/backend-ranking-requirement-bindings.json)
