# Protected circuit inspection and editing

The recipes bind revised public contracts to the exact pinned normal and
hard source records. Native reproduction keeps the original cases.

| Task | Recipe | Checked requirement |
| --- | --- | --- |
| 74 | `qhe74-split-barriers-graph-v1` | Ordered top-level barrier splitting, including empty segments and the contents of every segment |
| 79 | `qhe79-count-instructions-graph-v1` | Every top-level instruction instance, with the input structure preserved |
| 80 | `qhe80-count-gates-graph-v1` | Top-level Qiskit Gate instances, including symbolic and composite gates, with the input structure preserved |
| 95 | `qhe95-remove-barriers-graph-v1` | Barrier removal at the top level and inside control-flow blocks while preserving other operations |
| 99 | `qhe99-remove-unbound-gates-graph-v1` | Removal of top-level gates with free parameters in any argument or expression, with other operations preserved |

For editing, the judge freezes the expected output before the call. It
compares phase, registers, wire mapping, parameters, retained explicit
definitions and controlled base operations. A split contains one segment
more than the top-level barrier count. Every segment keeps the source
registers and global phase. Circuit names, metadata and labels are
outside the score.

Barrier removal preserves ordering on shared wires, including a classical
bit read by a condition that has no corresponding explicit operand.
Reordering independent instructions is accepted. The filter distinguishes
a Barrier from an ordinary gate named `barrier`. The pinned
`RemoveBarriers` pass removes by name, which drops that ordinary gate in
the authored collision case. The revised prompt gives neither suite a
preloaded removal pass. [Qiskit instruction](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.circuit.Instruction) ·
[Qiskit barrier removal](https://quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/qiskit.transpiler.passes.RemoveBarriers)

The parameter checks preserve non-gate instructions with symbolic values
and the content of retained blocks. For-loop ranges are compared as data
without running the loop or expanding a large range.

One authored implementation hit a Qiskit 2.4.2 panic when replacing a
control-flow operation by indexed assignment. The same panic reproduced
in direct native execution. The verified alternatives rebuild the result
through normal circuit append operations.

## Offline verification

Separate local production graph processes accepted 20 correct authored
controls and rejected ten wrong controls under Python 3.12.14 and Qiskit
2.4.2. The pinned tests accepted those ten wrong controls. The focused
regression passed 340 tests. No model calls were made, and Docker
isolation and independent task admission remain open.

Each offline v4 roster configured 62 of 143 tasks, with 81 pending and
zero invalid conditions. The full pinned suites have eight additional
external tasks each. The checked-in condition map covers 124 development
slots. The frozen plan passed ledger verification before generation.
All 114 requests shared with the previous plan retained the same
provider paths and bodies. [Development condition map](../../engine/examples/qhe-protected-development-conditions.json)

- Engine source digest `562fe891c02ea0bf59f4a01436926edbd0867cdc4d8fb4be61b3c1588f8571ee`
- Worker plan SHA-256 `96594dc73677d86cead98bdd22e7efa9096fb66cebe8216caab9952c97a5ded4`
- Worker report SHA-256 `2709c555403860b23ed02279ca406bba239ed56bafca894821632401b17c8eda`
- Normal roster SHA-256 `e533205fb1160ee4d71c9c8e8e70c1687542ac3ea2d3b0770071503744af0127`
- Hard roster SHA-256 `bb5f9fd704dfd70caa7fd27c62f296a708d65c35a01682a3faa1dc13351b45cf`
