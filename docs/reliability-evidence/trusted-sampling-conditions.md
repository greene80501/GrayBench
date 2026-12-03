# Protected sampling and shot conversion

The named recipes bind revised contracts to the exact pinned Task 37 and
Task 75 records in both suites. Native reproduction uses the original
prompts, reference answers, and tests.

| Task | Recipe | Checked behavior |
| --- | --- | --- |
| 37 | `qhe37-trusted-bv-sampling-graph-v1` | Complete Bernstein–Vazirani action for each of 30 one- to four-bit secrets, one local Aer shot per circuit, and extraction from an unchanged sampler result |
| 75 | `qhe75-trusted-shot-bools-graph-v1` | Conversion of one judge-owned shot per case to plain Python bools in circuit-wide classical-bit order |

The pinned Task 37 reference applies controlled-X gates to a zero input,
so the sampled bits are zeros even for a nonzero secret. Its test accepts
a fabricated result when the list length agrees with the stored shot count.
The protected judge compares the complete unitary against the analytic
Hadamard, XOR-oracle, and Hadamard action. It permits equivalent gates,
global phase, and a final ancilla-only unitary. The judge reconstructs
the circuit, measures only the input wires into `meas`, and takes one
shot on local Aer using optimization level 1 and seed 42. [Pinned result audit](primitive-containers.md) · [IBM's Bernstein–Vazirani derivation](https://quantum.cloud.ibm.com/learning/en/courses/fundamentals-of-quantum-algorithms/quantum-query-algorithms/deutsch-jozsa-algorithm)

The extraction phase receives the judge's `PrimitiveResult` with
`s=None`. Its first call has no preceding circuit construction. The
judge compares the ordered bitstrings against the shot before exposing
it to the candidate and verifies that the result's graph identity,
metadata, and packed shot data are preserved.

Task 75 uses 12 one-shot cases, including two independently sampled
instances of the same entangled circuit with different observed
outcomes. It also tests one through nine classical bits, permuted
measurement targets, and registers whose bit order differs from global
classical-bit order. Qiskit returns one named `BitArray` per classical
register. The judge maps each observed register bit to a circuit-wide
index before the candidate sees the inputs. [Qiskit primitive simulation](https://quantum.cloud.ibm.com/docs/en/qiskit/simulate-with-qiskit-sdk-primitives) · [Qiskit bit ordering](https://quantum.cloud.ibm.com/docs/en/guides/bit-ordering)

The trusted verdict retains the ordered shots and ordered hashes of the
exact outgoing calls and incoming replies that the judge processed.
Replay checks those hashes against the transcript and verifies the
declared observation shapes and register mappings. This evidence
verifies what the recorded judge saw. Container qualification and
independent admission are separate release gates.

## Offline verification

Separate local production candidate and judge workers accepted eight correct
controls and rejected 18 deliberately wrong controls. The original Task 37
references returned `00000` for `1111` in both suites, and both original Task
75 tests accepted a solution that looked up the expected outputs by width.
The revised cases rejected width lookup, result copying and mutation, direct
output preparation in place of the coherent algorithm, and resampling in
place of using the supplied shot.

The focused regression passed 113 tests with six skips. Worker controls used
Python 3.12.14, Qiskit 2.4.2, Aer 0.17.0, and Runtime Sampler 0.45.0 on the
local host. The largest cumulative outputs were 247,093 bytes for the
candidate and 158,058 bytes for the judge. Docker sandbox execution remains
unverified.

The v4 audit bound 81 of 143 offline tasks per suite, with 62 pending, zero
invalid conditions, and eight external tasks per full suite. The 162-slot
plan passed ledger verification without generating answers. For all 158
previously configured slots, the provider path and request body matched
their prior values. These checks made zero model requests.
[Development condition map](../../engine/examples/qhe-protected-development-conditions.json)

- Engine source digest `2ceee92fbfea1d7c66a3579972e46358dbfcb351d33d46be3bb8df3c83d5f296`
- Worker control plan SHA-256 `e92597389966918477ae03876f4d7f2dc1a828f53831a763b496ceed1cbd3a6b`
- Worker control report SHA-256 `97ec8f2b46bc910c63a9c6f1cf1cd944b62145897a5f950090598da293e426d1`
- Normal roster SHA-256 `8c3993b582512eda14e6e08eb84e0106354a2fe4663a735b8bdac768be6dd562`
- Hard roster SHA-256 `cc665b2b3613b5555f1cc7ef62738e9d1d20bd83cf90eabc916eab77d63ebcc1`
