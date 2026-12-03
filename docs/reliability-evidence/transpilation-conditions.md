# Transpilation, routing, and scheduling conditions

Tasks 16, 18, 19, 21, 22 and 25 bind the exact Normal and Hard
records. The protected conditions use Python 3.12, Qiskit 2.4.2,
and Qiskit IBM Runtime 0.45.0. The original prompts and graders remain
available through the native track.

| Task | Protected check | Example the original grader accepted |
| --- | --- | --- |
| 16, Cairo | Full mapped operator on varied inputs, including non-Clifford gates and partial readout | An empty physical circuit |
| 18, Sydney | Full ten-qubit GHZ operation, trivial initial layout, terminal barrier, and all ten measurement destinations | The same compilation with the initial H removed |
| 19, Toronto | Full eleven-qubit GHZ operation, nontrivial initial layout, terminal barrier, and depth bound | An X in place of the initial H |
| 21, Oslo | Full Bell operation starting from a connected physical pair | Control and target reversed |
| 22, Auckland | Full logical operation, target durations, padding, and latest feasible start times | The compiled Bell circuit without a schedule |
| 25, Lookahead | Physical links and the full GHZ operation after tracing SWAPs on five topologies | A chain of CX gates that prepares the same state from zero |

The physical checks use intrinsic instruction operands, verify the compiled
gate names and ordered operands against the pinned Target, and check that
both layout maps are inverses. They verify that the native instructions,
the exposed Python wrappers and the circuit bit lists agree. They also
check classical measurement destinations after routing. Both initial and
final permutations contribute to the mathematical expectation.
[Qiskit TranspileLayout](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.transpiler.TranspileLayout)

The Cairo check forms the operator on at most nine affected physical wires
and verifies all its entries up to global phase. All other physical wires
are untouched and fixed by the routing permutation. The Clifford gate
profile on the wider circuits supports an exact tableau comparison of
the entire operation. The public prompts give the output size and rotation
bounds. The preset, dense layout and Lookahead names describe the requested
workflows. Verdicts establish the observable circuit properties. Multiple
compilers can produce outputs with those properties.
[Qiskit Clifford](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.quantum_info.Clifford)

The schedule checker builds the minimum makespan from the emitted gate
dependencies and the target durations. It then walks the dependencies
backward to obtain each latest feasible start. It also verifies delay
units and per-wire padding. Two parallel workloads expose early
scheduling. The test includes optimized schedules with zero duration for
both an empty circuit and a virtual gate.
[Qiskit ALAP scheduling](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.transpiler.passes.ALAPScheduleAnalysis)

## Verification

All 164 focused tests passed. Separate staged local workers accepted 24
correct answers and rejected 38 incorrect answers over 116 exchanges.
One incorrect answer per task passed its exact original grader in each
suite. The protected verdict rejected the same answers. The worker
evidence exercises the production graph protocol on the host. Docker
isolation and release admission still need verification.

The development roster now configures 135 of 143 offline tasks in each
suite. The integrity-verified 270-slot ledger preserves all 258 earlier
provider request paths and bodies. Its generation attempts, generations
and judgments tables are empty. The authored checks made zero model calls.

| Evidence | SHA-256 |
| --- | --- |
| Engine source identity | `e61d88e115f116acf8582717b2ac0bbd7f85bf83f3a49545676a3117dd80106b` |
| Host plan | `99b52069b478cfb5ebf7f14c1e572b45144056cacec99d29263e094c781f5b0b` |
| Host report | `3df4623b064af9f4c87abb498be3e2bfd3b28a158e2108555f1622cd68a58562` |
| Pinned original outcomes | `96f39ff6c15f262bab4a175d69f29fd4d6d65515f511bcd070a8cd915d7a0ba7` |
| Focused JUnit report | `8e12dbbb0923ba59ae96dd20a6a48d5b03b0693f9bbcfd1f38f84f570ddc1c91` |
| Campaign setup file | `79fbcfb9bd00223be5304fea6971168377accee877ed9a774ded9ecf87e9976a` |
