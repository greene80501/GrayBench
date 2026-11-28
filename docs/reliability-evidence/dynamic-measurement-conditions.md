# Dynamic circuits and measurements

These protected development conditions bind the exact normal and hard
records. The native track runs the original Qiskit HumanEval checks.
[Qiskit HumanEval dataset](https://github.com/qiskit-community/qiskit-human-eval)

| Task | Trusted comparison |
| --- | --- |
| 51 | Verify the supplied preparation on the sender before coupling, then evaluate the complete two-by-two transfer matrix for each of four measurement branches across six input programs. Check the required wire interactions and terminal measurement. |
| 61 | Check the single qubit and classical bit, their registers, and the only measurement's operands. |
| 72 | Preserve the existing circuit prefix and phase. Compare the full conditional unitary for all 86 classical assignments across seven cases with one- through four-qubit gates, including an empty control list. |
| 73 | Preserve the existing circuit prefix. Verify the X-basis measurement projectors and exact qubit-to-classical-bit mapping across six operand cases. |
| 88 | Verify the unitary Hadamard preparation, both measurements and the complete X and Z branch operators. |

The teleportation check projects the trusted prefix operator onto each
sender and ancilla outcome, then composes the corresponding receiver
correction. Each resulting transfer matrix must equal half the supplied
preparation operator up to a branch-wide global phase. This checks the
entire linear action and its one-quarter branch probability. A later
receiver gate cannot replace the required sender preparation.

The condition checker supports both tuple predicates and Qiskit classical
expressions. Predicates read classical operands from the containing scope.
Each block's operation operands are mapped independently through the
IfElseOp's ordered wire attachments. The checker accepts nested conditions,
different register names where the contract permits, equivalent gate
decompositions and reversed truth-value polarity with correspondingly
reversed branches.
[Qiskit IfElseOp](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.IfElseOp) ·
[Classical expressions](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/circuit_classical)

The X-basis check compares the projectors of both outcomes on the
selected wire. This catches accumulated numerical error above the
tolerance in either outcome. Equivalent rotations with different row
phases give the same projectors. Task 88's
Z branch is evaluated as an operator because the preceding measurement
collapses the state and the second measurement alone cannot observe
that phase change.

## Verification

Both production graph workers ran in separate local processes using
only their staged runtime modules and the appropriate task payload.
The runs used Python 3.12.14, Qiskit 2.4.2 and NumPy 2.2.4. The workers
accepted 20 authored references or equivalent implementations and
rejected 28 incorrect ones. All 116 graph exchanges matched their
recorded transcripts. The largest transcript was 137,208 bytes. The
runs made zero model requests.
The focused regression passed 202 tests and skipped seven that require
pinned Docker images.

In the recorded local native comparison, the original checks accepted
their ten original references and ten limited controls. Those controls
omitted the teleportation Z correction, omitted the registers, used OR
in place of the all-bits predicate, fixed the destination to classical
bit 0, or omitted Z in Task 88. The native teleportation check contains
unseeded sampling, so its outcome was observed for these runs.

| Local evidence | SHA-256 |
| --- | --- |
| Control plan | `648120094ee3d254d04583251a226bb839daf3164111df2a18c3b73dc02944d3` |
| Protected verdicts | `6f6a6c6ce256f10ea7cb63add73aef0c4d8f20e7c009504993bdd38d23d61d18` |
| Original verdicts | `b84697a66858914d31fb3a07da12a8871fdf5ce5c9146fc0324f8c84a1e302be` |

The frozen roster covers 108 of 143 offline tasks in each suite. The
216-slot campaign ledger passed integrity and row verification with
zero generation attempts. All 206 prior provider request paths and
bodies matched their previous bytes. Docker isolation and release
admission remain pending.
[Development condition map](../../engine/examples/qhe-protected-development-conditions.json)
