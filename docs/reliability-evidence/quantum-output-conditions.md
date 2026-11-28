# Protected quantum state and operator outputs

The recipes bind revised contracts to the exact pinned normal and hard
records. The normal prefixes retain the source imports. Native
reproduction keeps the original prompts and tests.

| Task | Recipe | Checked requirement |
| --- | --- | --- |
| 5 | `qhe5-basis-index-one-graph-v1` | A circuit on one to six qubits prepares basis index one under deterministic density evolution |
| 39 | `qhe39-uniform-statevector-values-v1` | Dimensions, norm and full uniform amplitudes up to global phase, at every width from one through eight |
| 42 | `qhe42-pauli-combination-values-v1` | Every complex entry and both subsystem dimensions of the specified Pauli sum, including its sign and phase |
| 83 | `qhe83-bell-density-concurrence-values-v1` | The full phi-plus density matrix and its concurrence in the declared tuple order |
| 92 | `qhe92-bell-stabilizer-values-v1` | Equivalent phi-plus stabilizer and complete finite measurement probabilities |
| 105 | `qhe105-dihedral-action-values-v1` | The affine action and relative phase on each of four basis inputs |
| 106 | `qhe106-composed-dihedral-action-values-v1` | The complete composed affine action and relative phase |
| 107 | `qhe107-scalar-composition-values-v1` | The scalar coefficient and both subsystem dimensions |

Task 5 uses the protected circuit graph and the same deterministic
density-evolution code as Task 6. The other recipes use the existing
logical-value protocol. This accepts a correct `Operator` made with
`SparsePauliOp` even when Qiskit stores its matrix in an external buffer.
The value protocol encodes the supported numerical entries and
dimensions. Construction-method evidence requires separate observation.

The dihedral conditions compare the two-qubit affine map and phase
polynomial on the computational basis, with a common phase allowed.
The stabilizer condition accepts an alternate generator basis and
explicit zero-probability keys. The recipes disclose numeric tolerances
and transport bounds in their prompts.
[CNOTDihedral representation](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.quantum_info.CNOTDihedral) ·
[StabilizerState](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.quantum_info.StabilizerState)

## Offline verification

Separate local production candidate and judge processes accepted 48
correct controls, including all 16 exact pinned reference completions,
and rejected 16 wrong controls under Python 3.12.14 and Qiskit 2.4.2.
The pinned tests accepted six wrong controls and rejected six correct
alternatives across both suites. The focused regression passed 420 tests
with one skip. These checks made zero model calls. Docker isolation and
independent task admission remain open.

Each offline v4 roster configured 70 of 143 tasks, with 73 pending and
zero invalid conditions. Each full pinned suite has eight additional
external tasks. The checked-in map covers 140 development slots and
its frozen plan passed ledger verification before generation. All 124
provider paths and bodies shared with the prior plan matched.
[Development condition map](../../engine/examples/qhe-protected-development-conditions.json)

- Engine source digest `f30a7d18325b4a6481e7f491a345ebd681b7453893d1e8bc8bc01829d449a47b`
- Worker control plan SHA-256 `e7951961e55fd2ac9ae881dcf2f87cf4ba44c6f5994d5ad5f57714c0cc70c21a`
- Worker control report SHA-256 `0dd50c220a3c9f39017a99495878a3fe31b2d68490e449a11baf8548f4c7b868`
- Normal roster SHA-256 `0c7a9c8f89fdaa8d72d96932d0ffdd22e4cafa04372fdb6df72290f84e12284a`
- Hard roster SHA-256 `81165fa09e0cc5110b22846bb8925c80607834cf6125777daaf538556a2848dc`
