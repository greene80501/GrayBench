# Protected bitwise truth tables for Tasks 53–56

The pinned normal and hard checks inspect three count dictionaries per task.
An authored Python function that returns those counts directly can pass
without creating a circuit or running a sampler. The exact upstream tasks
and their Aer interfaces remain available for native reproduction.

| Task | Protected condition | Observable basis behavior |
| --- | --- | --- |
| 53 | `qhe53-reversible-xor-graph-v1` | 8-bit XOR into a target while preserving both inputs |
| 54 | `qhe54-reversible-and-graph-v1` | 3-bit AND into a target while preserving both inputs |
| 55 | `qhe55-reversible-or-graph-v1` | 3-bit OR into a target while preserving both inputs |
| 56 | `qhe56-reversible-not-graph-v1` | 8-bit NOT in place |

## Public circuit contract

The protected functions take no arguments and return an unmeasured numeric
Qiskit circuit. This gives the judge control over the initial inputs. For
each binary task it verifies \( (a,b,t)\mapsto(a,b,t\oplus f(a,b)) \), including
both values of each target bit. The three wire groups use the global
least-significant-first Qiskit qubit positions declared in the prompt.
For NOT each input wire is also its output wire.
[Qiskit bit ordering](https://quantum.cloud.ibm.com/docs/en/qiskit/bit-ordering).

The circuit may use any supported numeric unitary gate within one bit
position after expanding explicit `Gate` and `Instruction` wrappers. Each
basis column may have its own phase. The contract allows barriers and
overall numeric global phase. It specifies a maximum of eight wrapper
levels, 256 instructions including wrappers and barriers, and 1 MiB for
the graph message, state and process output.

## Complete basis coverage within the contract

The checker checks the operands and unitarity of every primitive and builds
a separate operator for each bit position. It compares the magnitude of
every matrix entry to the expected permutation, using an absolute tolerance
of \(10^{-10}\). Binary tasks have eight basis columns per bit position,
including both target values and every input pair. NOT has two columns per
bit position. The input preservation rule is part of the output row
comparison.

The one-bit-position rule makes the whole basis behavior a product of the
checked local permutations. The largest operator is eight-by-eight, even
for the 24-qubit XOR circuit. This proof concerns computational-basis
behavior under the specified structure and tolerance. The protected
verdict uses deterministic operator evaluation.
[Qiskit 2.4 Operator](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.quantum_info.Operator).

The campaign freezes the exact normal or hard source, the revised prompt,
the private checker and the graph transport. The revised contracts score
reversible circuit behavior. The original count tasks retain their native
judgment conditions. Independent admission and container verification
remain open.

## Offline verification

All eight pinned suite and task combinations accepted the authored
count-only functions. Those checks executed each exact pinned test body
and recorded the three calls. Separate production graph workers matched
all 24 authored circuit expectations on Windows with Python 3.12.14 and
Qiskit 2.4.2. Sixteen valid circuits passed and eight wrong circuits
failed. The checks made zero model requests and ran outside Docker.

- Plan SHA-256 `95b056548b90bda5d8feac36f872b75d922556b1413ce462da2e54b0486afac9`
- Report SHA-256 `0ed448eef8430fbf6064f1695fc5cd335ec154225d4497c1238c633c2513774f`
- Engine source `bf9cde1426d69e51cd484d4a48f61edb1337a0d3a36ee5db1bb6d10124f29258`

Each v1 extraction roster audit found 47 configured conditions among 143
offline tasks, with 96 pending and zero invalid conditions. All four
bitwise conditions also configured under v4. Twelve existing protected
value conditions still require their originally frozen v1 extractor.
