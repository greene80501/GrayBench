"""Verify both conditional preparation recipes against their frozen Protected plans."""

from pathlib import Path

from audit_circuit_synthesis_controls import change, main
from audit_published_test_differences import body_completion
from graybench.oracle_review import Probe

CORRECTION = """from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
wire, bits = QuantumRegister(1, 'wire'), ClassicalRegister(2, 'c')
qc = QuantumCircuit(wire, bits)
qc.h(0)
qc.measure(0, 0)
with qc.if_test((bits[0], 1)):
    qc.x(0)
qc.measure(0, 1)
return qc"""

CORRECTION_ELSE = change(
    CORRECTION,
    "with qc.if_test((bits[0], 1)):\n    qc.x(0)",
    "qc.barrier()\nwith qc.if_test((bits[0], 0)) as otherwise:\n"
    "    pass\nwith otherwise:\n    qc.x(0)",
)

PARITY_PREPARATION = """for bit in range(3):
    qc.h(bit)
    qc.measure(bit, bit)
"""

PARITY_CORRECTION = """left, middle, right = qc.clbits[:3]
odd = expr.bit_xor(expr.bit_xor(left, middle), right)
with qc.if_test(odd):
    qc.x(3)
"""

PARITY = f"""from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
from qiskit.circuit.classical import expr
qc = QuantumCircuit(
    QuantumRegister(4, 'data'), ClassicalRegister(3, 'm'), ClassicalRegister(1, 'out')
)
{PARITY_PREPARATION}{PARITY_CORRECTION}qc.measure(3, 3)
return qc"""

PARITY_ENUMERATED = """from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
bits = ClassicalRegister(4, 'measurements')
qc = QuantumCircuit(QuantumRegister(4, 'q'), bits)
qc.h(range(3))
qc.barrier()
qc.measure(range(3), range(3))
for state in (1, 2, 4, 7):
    with qc.if_test((bits, state)):
        qc.x(3)
qc.measure(3, 3)
return qc"""

ACCEPTED = {
    121: (
        ("bit-equality", "Correct with an equality condition on the measured bit.", CORRECTION),
        (
            "inverted-else",
            "Correct through the else branch of an inverted condition.",
            CORRECTION_ELSE,
        ),
    ),
    128: (
        (
            "split-register-xor",
            "Interleave preparation and measurements across split registers.",
            PARITY,
        ),
        (
            "enumerated-parity",
            "Use four disjoint register conditions for the odd values.",
            PARITY_ENUMERATED,
        ),
    ),
}

MUTATIONS = {
    121: (
        ("wrong-register", "Give the two-bit register a different name.", "2, 'c'", "2, 'other'"),
        ("no-hadamard", "Omit the H while keeping the first measurement.", "qc.h(0)\n", ""),
        ("no-first-measurement", "Remove the measurement into c[0].", "qc.measure(0, 0)\n", ""),
        (
            "measurement-before-preparation",
            "Measure first and prepare with H afterward.",
            "qc.h(0)\nqc.measure(0, 0)",
            "qc.measure(0, 0)\nqc.h(0)",
        ),
        ("correct-on-zero", "Apply X on the opposite branch.", "(bits[0], 1)", "(bits[0], 0)"),
        (
            "two-corrections",
            "Apply two X gates in the selected branch.",
            "    qc.x(0)",
            "    qc.x(0)\n    qc.x(0)",
        ),
        (
            "unconditional-reset",
            "Use unconditional reset even though the final classical bit can still be zero.",
            "with qc.if_test((bits[0], 1)):\n    qc.x(0)",
            "qc.reset(0)",
        ),
        (
            "wrong-final-bit",
            "Overwrite the first classical bit.",
            "qc.measure(0, 1)",
            "qc.measure(0, 0)",
        ),
    ),
    128: (
        (
            "missing-hadamard",
            "Omit preparation on one measured wire.",
            "    qc.h(bit)",
            "    if bit != 2:\n        qc.h(bit)",
        ),
        (
            "swapped-initial-bits",
            "Swap classical positions zero and two for the initial measurements.",
            "qc.measure(bit, bit)",
            "qc.measure(bit, 2 - bit)",
        ),
        (
            "early-conditional",
            "Evaluate the correction before measuring any of the three bits.",
            PARITY_PREPARATION + PARITY_CORRECTION,
            PARITY_CORRECTION + PARITY_PREPARATION,
        ),
        (
            "and-instead-of-xor",
            "Correct only when all three measurements are one.",
            "expr.bit_xor(expr.bit_xor(left, middle), right)",
            "expr.bit_and(expr.bit_and(left, middle), right)",
        ),
        (
            "wrong-target",
            "Apply the conditional operation on the third wire.",
            "    qc.x(3)",
            "    qc.x(2)",
        ),
        (
            "unconditional-x",
            "Apply X for even and odd values.",
            "with qc.if_test(odd):\n    qc.x(3)",
            "qc.x(3)",
        ),
        ("wrong-final-bit", "Write to classical bit two.", "qc.measure(3, 3)", "qc.measure(3, 2)"),
    ),
}

REQUIREMENTS = {
    121: (
        ("register", "in a single register named c.", "bit-equality", "wrong-register"),
        (
            "prepare-h",
            "Apply one H gate to qubit 0",
            "inverted-else",
            "no-hadamard",
        ),
        (
            "first-measurement",
            "measure it into c[0].",
            "bit-equality",
            "no-first-measurement",
        ),
        (
            "correction-count",
            "exactly one conditional X on qubit 0",
            "bit-equality",
            "two-corrections",
        ),
        (
            "correction-value",
            "if that measured bit is 1 and no X if it is 0.",
            "inverted-else",
            "correct-on-zero",
        ),
        (
            "conditional-structure",
            "Use one or more IfElseOp instructions for conditional X",
            "inverted-else",
            "unconditional-reset",
        ),
        (
            "final-measurement",
            "Finally measure qubit 0 into c[1].",
            "bit-equality",
            "wrong-final-bit",
        ),
    ),
    128: (
        (
            "prepare-h",
            "Apply one H gate to each of qubits 0 through 2",
            "split-register-xor",
            "missing-hadamard",
        ),
        (
            "measurement-positions",
            "measure each into the classical bit at the same circuit position.",
            "split-register-xor",
            "swapped-initial-bits",
        ),
        (
            "measurement-order",
            "Complete all three measurements before any condition.",
            "enumerated-parity",
            "early-conditional",
        ),
        (
            "parity",
            "when the XOR of the three measurements is 1 and no X when it is 0.",
            "enumerated-parity",
            "and-instead-of-xor",
        ),
        (
            "correction-target",
            "Apply exactly one conditional X to qubit 3",
            "split-register-xor",
            "wrong-target",
        ),
        (
            "conditional-structure",
            "Use one or more IfElseOp instructions for conditional X",
            "enumerated-parity",
            "unconditional-x",
        ),
        (
            "final-measurement",
            "Finally measure qubit 3 into classical bit 3.",
            "split-register-xor",
            "wrong-final-bit",
        ),
    ),
}


def probes(source):
    number = int(source.public.task_id.rsplit("/", 1)[-1])
    reference = ACCEPTED[number][0][2]
    accepted = (
        Probe(name, "pass", rationale, body_completion(source, "", body))
        for name, rationale, body in ACCEPTED[number]
    )
    rejected = (
        Probe(
            name,
            "fail",
            rationale,
            body_completion(source, "", change(reference, old, new)),
        )
        for name, rationale, old, new in MUTATIONS[number]
    )
    return (*accepted, *rejected)


if __name__ == "__main__":
    main(
        requirement_definitions=REQUIREMENTS,
        probes_for=probes,
        schema="frozen-conditional-preparation-controls-v1",
        script=Path(__file__),
        description=__doc__,
    )
