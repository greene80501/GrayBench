# Protected Bloch-sphere coverage for Tasks 109 and 111

The pinned Task 109 check accepts a single Hadamard that always produces the
same equatorial state. The pinned Task 111 check accepts a pair of Z rotations
that leave the state at the north pole. The native reproduction tests, task
records and evidence are available in the [Task 109 audit](task109-oracle-review.md)
and [Task 111 audit](task111-bloch-oracle-review.md).

| Condition | Circuit contract |
| --- | --- |
| `qhe109-equator-coverage-graph-v1` | One real parameter and coverage of the entire equator |
| `qhe111-bloch-sphere-coverage-graph-v1` | Two independent real inputs and coverage of the entire sphere |

Both contracts use one qubit initialized in \(\lvert 0 \rangle\), a public
two-unitary-instruction limit, and a bounded vocabulary of affine-angle
rotations and fixed unitaries. The verifier accepts the declared fixed-axis
rotation form. A U gate counts as one top-level instruction. The instruction
limit defines this recipe's resource rule.

## Continuous coverage and numerical checks

The trusted checker reads the top-level instructions from the reconstructed
circuit. It uses ordered Pauli rotation components for standard parameterized
gates, computes fixed gates' action on the Pauli basis, commutes fixed rotations
to the end, and simplifies redundant rotations. Parameters are tracked by
identity, including vector elements. Structured affine expressions support
finite real offsets and numerically stable scalings and linear mixes.
U and R decompositions follow the pinned SDK's matrix definitions.
[Qiskit 2.4 UGate](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.library.UGate)
and [Qiskit 2.4 RGate](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.library.RGate).

Task 109 requires a varying effective rotation whose axis is perpendicular to
the initial Bloch vector. The final fixed rotation must carry the axis to the
equator's normal. A nonzero affine gain lets the rotation take every angle.
Task 111 requires two independent varying rotations. The first effective
rotation sweeps a great circle containing the second axis and its antipode.
The second rotation reaches each latitude around that axis. An invertible
angle map permits every pair of angles, and the final fixed rotation preserves
whole-sphere reachability.

These conditions provide a continuous coverage argument for the defined
families up to the numerical tolerances of the checker. The checker also
compares Qiskit statevectors with the rotation representation at predetermined
angle bindings. The axis tolerance is \(10^{-10}\), the relative smallest
singular value threshold is \(10^{-12}\), and the Bloch component witness
tolerance is \(10^{-8}\). The method accepts slow and repeated rotations with
the same criteria as other affine parameterizations. See the [Task 109 parameterization
audit](task109-parameterization-contract.md).

Task 111 scores reachable pure states. A uniform distribution on the sphere
depends on a probability measure on the input parameters. The circuit contract
leaves that measure unspecified.

## Verification scope

Both tasks use the protected delta graph recipe with \(1\) MiB message, graph
state and process output limits. Each normal and hard revision binds its exact
pinned source, revised public prompt and private checker. The tests exercise
both reference circuits, independent alternatives, wrong axes, partial or
constant coverage, rank-deficient expressions, extra resources, and the bound
transport format. Tests also verify campaign reconstruction and request privacy.

Independent review found a shared Qiskit graph replay limit. Qiskit encodes
`a / 2 + a / 3` in rational form. Reconstruction by Python arithmetic combines
the constants into a floating-point coefficient, so the graph's exact state
verification rejects the reconstruction before scoring. The directly
parameterized affine form `(1 / 2 + 1 / 3) * a` avoids that rewrite. The public
contract discloses the lossless replay requirement, and the bridge records a
reconstruction failure as an infrastructure outcome. Full transport coverage,
independent task admission, and real container verification remain open.

The separately versioned [affine circuit value conditions](affine-circuit-values.md)
score this class of expressions using the original circuit records.

On Windows with Python 3.12.14 and Qiskit 2.4.2, 24 authored controls completed
over the production candidate and judge processes. All 12 correct circuits
passed and all 12 wrong circuits failed for the expected reason. These host
fixtures exercised code extraction, separate workers and delta graph exchange.
They made zero model requests and ran outside Docker.

The host evidence binds the following digests.

- Plan SHA-256 `e8c855fca6551bfccb3eab6eb5d70cf87df168773399aa44406fa67abb8f2c5d`
- Report SHA-256 `90ba56f167517ddb3dd2a4f0e30e613429f1c9fafd502487cb383d539b5b0e4d`
- Engine source `ac8d5b855a9fdad50db25ac70fd229df100ffa03a9fe8cfd12aa77c3495efa80`

Both offline roster checks found 38 configured tasks and 105 pending tasks
among 143 offline tasks in each suite, with zero invalid conditions.
