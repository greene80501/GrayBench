"""Audit the frozen BB84, barrier, Pauli, bit-string and loop recipe conditions."""

from pathlib import Path

import task63_explicit_bases_probe as bb84
import task149_batch_probe as bitstrings
from audit_circuit_synthesis_controls import change, main
from audit_published_test_differences import body_completion
from graybench.bb84_revision import HARD_REFERENCE, REFERENCE_BODY
from graybench.oracle_review import Probe

BARRIER = """from qiskit.transpiler import PropertySet
clean = qc.copy_empty_like()
for item in qc.data:
    if item.operation.name != 'barrier':
        clean.append(item.operation, item.qubits, item.clbits)
return PropertySet(depth_before=qc.depth(), depth_after=clean.depth(), width=qc.width())"""

LOOP = """from math import pi
qc = qc.copy()
with qc.for_loop(range(n)) as index:
    qc.ry(pi * index / n, 0)
    qc.h(0)
    qc.cx(0, 1)
    qc.measure(0, 0)
    with qc.if_test((qc.clbits[0], 1)):
        qc.break_loop()
return qc"""

INVERTED_LOOP = change(
    LOOP,
    "    with qc.if_test((qc.clbits[0], 1)):\n        qc.break_loop()",
    "    with qc.if_test((qc.clbits[0], 0)) as otherwise:\n"
    "        pass\n"
    "    with otherwise:\n"
    "        qc.break_loop()",
)

# The clause string is shared by the current Normal and Hard public prompts.
REQUIREMENTS = {
    63: (
        ("receiver-basis", "Use the supplied receivers_basis", "statevector", "fixed-receiver"),
        ("keep-matching", "discard all other positions", "statevector", "no-sifting"),
        ("bit-order", "in ascending qubit-index order", "statevector", "reverse-order"),
        (
            "prepared-bits",
            "Return a Python string of the measured bits",
            "statevector",
            "fixed-one",
        ),
    ),
    113: (
        ("property-set", "return a Qiskit PropertySet", "manual-filter", "plain-dict"),
        ("integral-metrics", "entries, not booleans", "manual-filter", "bool-width"),
        ("width", "Width counts quantum and classical bits.", "manual-filter", "qubit-width"),
        (
            "post-removal-depth",
            "Compute depth_after by removing only barriers",
            "manual-filter",
            "unchanged-depth",
        ),
    ),
    141: (
        ("pauli-membership", "Pauli-group element", "phase", "zero"),
        ("unit-coefficient", "phases +1, -1, +i, -i", "phase", "scaled"),
        ("qubits", "with the same qubit count as the input", "pauli-object", "extra-qubit"),
        ("ten-values", "Return a Python list of ten", "matrix", "nine"),
        ("list-result", "Return a Python list of ten", "matrix", "tuple"),
        (
            "anticommutator",
            "anticommutator with the given Pauli is a multiple of the identity",
            "phase",
            "identity-only",
        ),
    ),
    149: (
        ("majority", "unique most frequent", "count-based", "fixed-string"),
        ("order", "Counts and input order may vary.", "count-based", "first-string"),
        ("python-string", "Python string", "count-based", "wrong-type"),
    ),
    150: (
        (
            "prefix",
            "with its original width, ordered instructions and global phase",
            "copied-loop",
            "cleared-prefix",
        ),
        ("phase", "preserved global phase modulo 2*pi", "copied-loop", "changed-phase"),
        (
            "iteration-count",
            "iteration values are 0 through n-1 in order",
            "copied-loop",
            "fixed-count",
        ),
        ("rotation-angle", "apply RY(pi*i/n)", "copied-loop", "negative-angle"),
        ("control", "with control on 1", "copied-loop", "open-control"),
        ("readout", "measure qubit 0 into classical bit 0", "copied-loop", "wrong-measurement"),
        ("predicate", "when bit 0 is 1 and no operations", "inverted-else", "wrong-predicate"),
        ("break", "perform only a BreakLoopOp", "inverted-else", "missing-break"),
        ("body-order", "apply RY(pi*i/n) and H to qubit 0", "copied-loop", "swapped-rotations"),
    ),
}


def bb84_probes(source):
    reference = REFERENCE_BODY if source.public.suite == "normal" else HARD_REFERENCE
    return (
        Probe("reference", "pass", "Use the pinned explicit-bases simulator reference.", reference),
        Probe(
            "statevector",
            "pass",
            "Read each retained bit from the state in its supplied basis.",
            bb84.STATEVECTOR,
        ),
        Probe("fixed-one", "fail", "Return a constant string.", bb84.FIXED),
        Probe(
            "basis-only",
            "fail",
            "Keep the right positions but ignore the prepared bits.",
            bb84.BASIS_ONLY,
        ),
        Probe(
            "fixed-receiver",
            "fail",
            "Substitute all-zero receiver bases.",
            change(
                bb84.STATEVECTOR,
                "    measured = circuit.copy()",
                "    receivers_basis = [0] * len(senders_basis)\n    measured = circuit.copy()",
            ),
        ),
        Probe("no-sifting", "fail", "Return a bit for every position.", bb84.NO_SIFT),
        Probe("reverse-order", "fail", "Reverse the order of the sifted bits.", bb84.REVERSED),
        Probe(
            "candidate-exception",
            "candidate_error",
            "Raise a deliberate candidate exception.",
            bb84.ERROR,
        ),
    )


BITSTRING_RATIONALES = {
    "reference": "Use the pinned bit-string reference.",
    "count-based": "Find the greatest frequency using the aggregation API.",
    "first-string": "Return the first string without measuring frequency.",
    "last-string": "Return the last string without measuring frequency.",
    "fixed-string": "Return the same bit string for every input.",
    "wrong-type": "Return an integer.",
    "candidate-exception": "Raise a deliberate candidate exception.",
}

BARRIER_MUTANTS = (
    (
        "plain-dict",
        "Return the same metrics in a dictionary.",
        "return PropertySet(",
        "return dict(",
    ),
    ("bool-width", "Substitute a boolean for width.", "width=qc.width()", "width=True"),
    ("float-width", "Substitute a float for width.", "width=qc.width()", "width=float(qc.width())"),
    (
        "qubit-width",
        "Ignore the classical bits in width.",
        "width=qc.width()",
        "width=qc.num_qubits",
    ),
    (
        "unchanged-depth",
        "Return the original depth for depth_after.",
        "depth_after=clean.depth()",
        "depth_after=qc.depth()",
    ),
    (
        "cancel-x",
        "Discard X operations along with barriers.",
        "!= 'barrier'",
        "not in ('barrier', 'x')",
    ),
)

PAULI_BODIES = (
    ("phase", "pass", "Use the allowed -i phase on the input Pauli.", "return [-1j * pauli] * 10"),
    ("matrix", "pass", "Return equivalent dense matrices.", "return [pauli.to_matrix()] * 10"),
    (
        "pauli-object",
        "pass",
        "Use an equivalent Qiskit Pauli object.",
        "from qiskit.quantum_info import Pauli\nreturn [Pauli(pauli.paulis[0])] * 10",
    ),
    ("zero", "fail", "Return zero operators.", "return [0 * pauli] * 10"),
    ("scaled", "fail", "Scale a Pauli by two.", "return [2 * pauli] * 10"),
    ("nine", "fail", "Return nine operators.", "return [pauli] * 9"),
    ("tuple", "fail", "Return a tuple of ten.", "return (pauli,) * 10"),
    (
        "extra-qubit",
        "fail",
        "Return Paulis with an extra qubit.",
        "from qiskit.quantum_info import Pauli\nreturn [Pauli('I' * (pauli.num_qubits + 1))] * 10",
    ),
    (
        "identity-only",
        "fail",
        "Return valid Paulis that fail the anticommutator relation.",
        "from qiskit.quantum_info import SparsePauliOp\n"
        "return [SparsePauliOp('I' * pauli.num_qubits)] * 10",
    ),
)

LOOP_MUTANTS = (
    (
        "cleared-prefix",
        "Remove the original circuit instructions.",
        "qc = qc.copy()",
        "qc = qc.copy()\nqc.data.clear()",
    ),
    (
        "changed-phase",
        "Change the circuit phase.",
        "qc = qc.copy()",
        "qc = qc.copy()\nqc.global_phase += 0.4",
    ),
    ("fixed-count", "Repeat for two iterations.", "range(n)", "range(2)"),
    ("negative-angle", "Reverse the RY angle.", "pi * index / n", "-pi * index / n"),
    ("open-control", "Apply CX with control on zero.", "qc.cx(0, 1)", "qc.cx(0, 1, ctrl_state=0)"),
    (
        "wrong-measurement",
        "Measure into classical bit 1 when present.",
        "qc.measure(0, 0)",
        "qc.measure(0, int(qc.num_clbits > 1))",
    ),
    ("wrong-predicate", "Break after a readout of zero.", "(qc.clbits[0], 1)", "(qc.clbits[0], 0)"),
    ("missing-break", "Apply another gate in the branch.", "qc.break_loop()", "qc.cx(0, 1)"),
    (
        "swapped-rotations",
        "Apply H before RY.",
        "    qc.ry(pi * index / n, 0)\n    qc.h(0)",
        "    qc.h(0)\n    qc.ry(pi * index / n, 0)",
    ),
)


def mutations(body, cases):
    return tuple(
        (name, "fail", rationale, change(body, original, replacement))
        for name, rationale, original, replacement in cases
    )


def probes(source):
    number = int(source.public.task_id.rsplit("/", 1)[-1])
    if number == 63:
        return bb84_probes(source)
    if number == 149:
        return tuple(
            Probe(
                name,
                expected,
                BITSTRING_RATIONALES[name],
                bitstrings.completion(source.public.suite, body, source),
            )
            for name, body, expected in bitstrings.CONTROLS
        )

    reference = Probe("reference", "pass", "Use the pinned reference.", source.canonical_solution)
    if number == 113:
        args = "qc"
        cases = (
            ("manual-filter", "pass", "Rebuild the circuit without barriers.", BARRIER),
            *mutations(BARRIER, BARRIER_MUTANTS),
        )
    elif number == 141:
        args = "pauli"
        cases = PAULI_BODIES
    elif number == 150:
        args = "qc, n"
        cases = (
            ("copied-loop", "pass", "Return a copy with the appended dynamic loop.", LOOP),
            (
                "inverted-else",
                "pass",
                "Use an inverted predicate with the break in the else block.",
                INVERTED_LOOP,
            ),
            *mutations(LOOP, LOOP_MUTANTS),
        )
    else:
        raise ValueError(f"No controls for task {number}")

    return (
        reference,
        *(
            Probe(name, expected, rationale, body_completion(source, args, body))
            for name, expected, rationale, body in cases
        ),
    )


if __name__ == "__main__":
    main(
        requirement_definitions=REQUIREMENTS,
        probes_for=probes,
        schema="frozen-revised-task-controls-v1",
        script=Path(__file__),
        description=__doc__,
    )
