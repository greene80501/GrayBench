# Backend profiles and noise conditions

Tasks 103, 114, 115, 124, 131 and 135 bind the exact Normal and Hard
source records to protected development contracts. They use the offline
snapshots in Qiskit IBM Runtime 0.45.0 with Qiskit 2.4.2 and Aer 0.17.0.

| Task | Protected verification | Example admitted by the original grader |
| --- | --- | --- |
| 103 | Distinct fake backend classes for several operation filters, retaining ECR as the default | Returns an extra copy of an expected name |
| 114 | Six directed edges and the exact vertices, including isolated qubit 7 | Doubles a directed edge |
| 115 | Four directed placements with named, independent U gate parameters and finite positive hardware properties | Binds the U gate to numeric angles |
| 124 | All Cairo gate channel actions, readout rows, basis, and delay relaxation | Removes the delay pass |
| 131 | Exact available configuration across seven backends, including absent metadata and unknown-name handling | Returns the Cairo data for every name |
| 135 | Global and local stochastic matrices for several asymmetric rate pairs | Ignores the supplied rates and uses the original defaults |

The worker records native CouplingMap vertices and edges, Target placement
and property data, and the supported Aer noise scope. The trusted judge
receives immutable, bounded records of each call. A model can reuse a native
object across calls and each returned value gets its own snapshot. An Aer
noise record contains basis and noise metadata, real readout confusion matrices, complex superoperators
for local and global quantum errors, and optional parameters of one standard
delay-only relaxation pass. The record covers channels of at most two
qubits and physical indices through 255. Quantum channels come from the
serialized gate names and parameters that Aer consumes and can use equivalent
decompositions. For example, Aer executes the serialized name `id` even if
a custom Python instruction with that name wraps a nontrivial channel.
Absolute tolerance is 1e-10 for probabilities, channel
values and thermal populations. Relaxation times use relative tolerance
1e-10 to preserve the scale of the device snapshot.
[NoiseModel API](https://qiskit.github.io/qiskit-aer/stubs/qiskit_aer.noise.NoiseModel.html) ·
[RelaxationNoisePass API](https://qiskit.github.io/qiskit-aer/stubs/qiskit_aer.noise.RelaxationNoisePass.html)

A deterministic Aer density-matrix check applied X to qubit 0 and then
waited 200 microseconds. The pinned Cairo noise model produced an
excited-state probability of 0.05183358250018183. Removing the delay
relaxation pass raised it to 0.9994872153839495. Aer 0.17.0 reports the
two NoiseModel objects equal. The protected grader checks both the
registered gate channels and the separate delay profile.
The projected channel matched AerSimulator's full superoperator exactly
for the pinned X error on qubit 0 and ECR error on qubits (1, 2).

Some installed fake snapshots omit configured supported instruction names.
The public condition represents that absence as `None`. The same rule
preserves a missing coupling map, as in FakeArmonkV2.

The public graph projection measures declared bounded values.
Runtime attestation and container isolation require separate evidence.

## Verification

The focused regression passed 131 tests. Separate staged host
processes accepted 26 correct answers and rejected 38 incorrect ones
across 156 graph exchanges. The pinned original graders accepted their
reference answers and one weak-check control per task and suite. The
host rehearsal ran Python 3.12.14 with the pinned Qiskit packages.

The development condition map now configures 124 of 143 offline tasks
per suite. The verified 248-slot ledger preserves all 236 earlier
provider request paths and bodies and records zero generation attempts.

| Evidence | SHA-256 |
| --- | --- |
| Engine source identity | `aabd2d9811ffdbbf2e233e8baa4b05aa6f1ca99bcb1252695613088c3fee9b77` |
| Host plan | `3b62aea7394886a37efa643577047d4386fc64b03a9ee461542685ceb1e227cd` |
| Host report | `c9e11a4fece3d4510fdf8205f1b9e634ebf8bc78e4f7567ea9a23384d25a6c8b` |
| Pinned original outcomes | `49036b8c8f92c3547961a3caeea55cd30e25d13f5c0ed1b6bb0578407df46632` |
| AerSimulator cross-check | `e1c2f8fed2b41348e2cbea79a42aa79a59180b45aea543c2c7aab104d1809f76` |
| Campaign setup identity | `0fd868b670e6c873c1925d4c3dd6422425495108f1ed54009cdad19934751e7a` |
