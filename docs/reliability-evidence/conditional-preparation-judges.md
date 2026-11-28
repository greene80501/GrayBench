# Conditional preparation judges for Tasks 121 and 128

The original Task 121 checker accepted unconditional reset in place of
conditional X and accepted a circuit missing its first measurement. The
Task 128 checker accepted a circuit with none of the three required
Hadamards. [Task 121 diagnostic](task121-conditional-oracle-review.md) ·
[Task 128 diagnostic](task128-conditional-preparation-oracle-review.md)

| Recipe | Preparation and measurement | Required conditional behavior |
| --- | --- | --- |
| `qhe121-conditional-correction-graph-v1` | Apply H to the one qubit. Measure into `c[0]`. | Apply one X only when the measured value is 1, then measure the qubit into `c[1]`. |
| `qhe128-parity-preparation-graph-v1` | Apply H to each of the first three qubits and measure each into the corresponding classical position. | Apply one X to the fourth qubit only on odd parity, then measure it into classical bit 3. |

The protected checker inspects the decoded circuit's literal H and X
operations and follows physical bit positions through the conditionals.
It counts X operations on the target wire for every measurement result.
Task 121 checks two cases and Task 128 checks eight. Every even outcome
must select zero X operations and every odd outcome exactly one.

The checker accepts tuple comparisons on a bit or register, Boolean
and unsigned integer conditions, casts, shifts, indexing, separate
conditions for disjoint values, nested or else branches, and explicit
block circuits. Conditions read bits in their enclosing circuit.
Branch operands map each block back to those circuit positions.
Untouched classical bits start at zero.
[Qiskit's classical expressions](https://eu-de.quantum.cloud.ibm.com/docs/en/api/qiskit/2.4/circuit_classical)

Both recipes bind the exact pinned task record, a separate public
contract, the private checker, and graph protocol 4 delta transport.
They are available in standalone and explicit mixed development
campaigns. [Explicit task conditions](mixed-task-conditions.md)

The public contract uses named H and X gates, measurement and
`IfElseOp` instructions. It allows barriers and declares the limits
on circuit instructions, nested conditions, expression trees and
graph transport. The original prompts, checkers and references stay
pinned alongside these separate development conditions.

Each suite ran 17 correct and 13 deliberately incorrect controls
through separate local production candidate and judge processes
on Windows with Python 3.12.14 and Qiskit 2.4.2. All 60 verdicts
matched the predeclared outcomes, and all captured transcripts
matched their saved hashes. These runs sent zero model API requests.
The focused regression passed 213 tests with eight skips.

Offline planning and ledger verification succeeded for a two-task
campaign in each suite. The full roster audit counted 36 configured
and 107 pending offline tasks per suite, with eight external-service
tasks outside the offline population. The audited judge digests for
both conditions matched the worker plans. Docker isolation,
independent task admission and live benchmark results remain pending.
