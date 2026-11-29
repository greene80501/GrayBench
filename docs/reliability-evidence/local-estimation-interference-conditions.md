# Local estimation and interference conditions

The protected revisions of Tasks 35, 49 and 68 bind the exact Normal
and Hard source records. The native track retains each original public
prompt and grader. The protected checks use Python 3.12, Qiskit 2.4.2
and Qiskit IBM Runtime 0.45.0. Task 35 also pins Qiskit Aer 0.17.0.

| Task | Protected behavior | Original grader accepted |
| --- | --- | --- |
| 35, FakeAuckland estimation | Bound EfficientSU2 circuit, pinned physical instruction stream, signed mapped Z observable, and independently repeated seeded expectation | A job containing a fixed expectation of 0.33 |
| 49, simulated interferometer | Full two-qubit operator up to global phase | A different operator that prepares the same state from zero |
| 68, repeated observation | The exact RY sequence and classical observation destinations, with all three event probabilities | Fixed output probabilities without a circuit |

Task 35 uses the fake backend's calibrated Target, optimization level 1,
transpiler seed 789 and simulator seed 2718. The reference builds and
compiles the parameterized template before binding the 30 angles. The
checker verifies the physical instruction sequence and the full logical
operation independently. It groups Pauli coefficients with their phases
and checks the coefficient-one Z on the original last logical qubit
after applying the layout. The local estimator runs on the trusted
reference circuit with precision 1/64, which produces 4,096 shots.

The original Task 35 example supplied a coupling-map override alongside
the fake backend. The protected condition publicly specifies the full
Target, since that override changes the layout and the noisy workload.
The job name comes from the source task. The protected condition measures
the legacy local Runtime estimator. Hardware-side DD and TREX are outside
this local profile. [IBM Quantum local mode](https://quantum.cloud.ibm.com/docs/en/ibm-quantum-compute/local-testing-mode)

Task 49 validates the unitary on all inputs. Equivalent decompositions
are accepted up to global phase. Task 68 simulates one qubit and keeps the
sequence of measurement results in classical bits. The trusted checker
propagates the two possible post-measurement states, and checks the
probabilities of an all-zero history, a final zero with an earlier one,
and a final one. The rotation-only branch terminates in one. The supplied
cycle counts exercise the endpoints and intermediate values as well as
the upstream default of 25.

| Observation workload | All zero | Final zero with an earlier one | Final one |
| --- | ---: | ---: | ---: |
| Repeated, 3 cycles | 0.421875000 | 0.140625000 | 0.437500000 |
| Repeated, 25 cycles | 0.905959159 | 0.004261126 | 0.089779715 |
| Repeated, 50 cycles | 0.951842079 | 0.001137501 | 0.047020420 |

## Verification

All 140 focused tests passed. Separate staged local workers accepted
12 correct answers and rejected 30 incorrect answers over 78 exchanges.
The six paired original checks accepted the weak answers. The two
Task 35 comparisons used the same constant expectation exposed through
the original job interface and the protected artifact interface.

The Normal and Hard roster audits each report 143 configured offline
tasks and zero pending or invalid conditions. The integrity-verified
ledger has 286 slots. The request audit retained all 280 earlier
provider paths and bodies, and the ledger recorded zero attempts,
generations or judgments. An actual `campaign-run` preflight on a ledger
copy stopped on the unavailable frozen image with zero steps and before
creating the provider transport. Docker qualification and release
admission remain pending.

| Evidence | SHA-256 |
| --- | --- |
| Engine source identity | `cb4a62503467c096262f4ede54f15d0ff0a34d7498c797dd5c9158a2a105430b` |
| Host plan | `debd212dc7e29b96c718070f267b28164a7824a5da5b9b1b816f123568aff1eb` |
| Host report | `c1b96aefafcfbab61a21e6af759d22ac5b8ec4b81ff8374d9b532c1e3d150f9d` |
| Local numeric observations | `21100e02abb1f680185b388124ec8afba850dc1b19024aae91ad330692727f54` |
| Original-grader comparisons | `afa56324ee27377ce2b8d7f3a5f164ee88d8b38d1cac9dfb00685575abf51ac9` |
| Focused JUnit report | `12efdae325ab4404acdf5d8c984d9f18617b56a0163bb6becaa38933f7a6fa08` |
| Campaign setup file | `6c98083ffd7b5850088c546630efd0c9bd3103364e4ac9e1bf962d8f2ce29f8d` |
| Complete-plan runtime preflight | `030670dc307de85ad1f3eb34e078088dd9ab5f384598846dc27540366f0aff1b` |
