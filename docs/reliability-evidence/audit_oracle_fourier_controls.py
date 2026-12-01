"""Verify authored oracle and Fourier controls against frozen Protected judges."""

from pathlib import Path

from audit_circuit_synthesis_controls import main
from audit_published_test_differences import body_completion
from graybench.oracle_fourier_revisions import ALGORITHM_RECIPES
from graybench.oracle_review import Probe

CIRCUIT = "from qiskit import QuantumCircuit\n"
SYNTH = "from qiskit.synthesis import synth_qft_full\n"
CLASSIFY = """from qiskit.quantum_info import Operator
action = Operator(oracle).data
target = 1 << (oracle.num_qubits - 1)
flipped = sum(abs(action[x ^ target, x]) > 0.5 for x in range(target))
"""
PHASE_CLASSIFY = """import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector
qc = QuantumCircuit(oracle.num_qubits)
qc.x(qc.num_qubits - 1)
qc.h(range(qc.num_qubits))
qc.compose(oracle, inplace=True)
qc.h(range(qc.num_qubits))
state = Statevector(qc)
half = len(state.data) // 2
return np.isclose(abs(state.data[0])**2 + abs(state.data[half])**2, 1, atol=1e-9, rtol=0)"""
BV = (
    CIRCUIT
    + """qc = QuantumCircuit(len(s) + 1)
for qubit, bit in enumerate(reversed(s)):
    if bit == '1':
        qc.cx(qubit, len(s))
return qc"""
)
BV_PHASE = (
    CIRCUIT
    + """qc = QuantumCircuit(len(s) + 1, global_phase=0.14)
qc.h(len(s))
for qubit, bit in enumerate(reversed(s)):
    if bit == '1':
        qc.cz(qubit, len(s))
qc.h(len(s))
return qc"""
)
FORWARD = (
    CIRCUIT
    + """from math import pi
qc = QuantumCircuit(n)
for target in reversed(range(n)):
    qc.h(target)
    for control in range(target):
        qc.cp(pi / (1 << (target - control)), control, target)
for wire in range(n // 2):
    qc.swap(wire, n - 1 - wire)
return qc"""
)
INVERSE = (
    CIRCUIT
    + """from math import pi
qc = QuantumCircuit(num_qubits)
for target in range(num_qubits):
    for control in reversed(range(target)):
        qc.cp(-pi / (1 << (target - control)), control, target)
    qc.h(target)
return qc"""
)
SYNTH_INVERSE = SYNTH + "qc = synth_qft_full(num_qubits, inverse=True, do_swaps=False)\n"

CONTROLS = {
    23: (
        (
            "constant-zero",
            "pass",
            "XOR zero with every target.",
            CIRCUIT + "return QuantumCircuit(3)",
        ),
        (
            "constant-one",
            "pass",
            "XOR one with every target up to global phase.",
            CIRCUIT + "qc = QuantumCircuit(3, global_phase=0.49)\nqc.x(2)\nqc.barrier()\nreturn qc",
        ),
        (
            "conditional-target",
            "fail",
            "Flip the target only when input zero is set.",
            CIRCUIT + "qc = QuantumCircuit(3)\nqc.cx(0, 2)\nreturn qc",
        ),
        (
            "modified-input",
            "fail",
            "Modify an input while flipping the target.",
            CIRCUIT + "qc = QuantumCircuit(3)\nqc.x(2)\nqc.x(0)\nreturn qc",
        ),
        (
            "wrong-width",
            "fail",
            "Use two wires in place of three.",
            CIRCUIT + "return QuantumCircuit(2)",
        ),
        (
            "relative-phase",
            "fail",
            "Change a relative phase while preserving bit values.",
            CIRCUIT + "qc = QuantumCircuit(3)\nqc.z(0)\nreturn qc",
        ),
    ),
    24: (
        (
            "truth-table",
            "pass",
            "Classify by the target action on every input column.",
            CLASSIFY + "return bool(flipped in (0, target))",
        ),
        (
            "phase-kickback",
            "pass",
            "Classify by phase kickback and return a NumPy Boolean.",
            PHASE_CLASSIFY,
        ),
        ("always-other", "fail", "Reject even a constant function.", "return False"),
        ("always-constant", "fail", "Accept even a balanced function.", "return True"),
        (
            "assume-balanced",
            "fail",
            "Misclassify just the unbalanced nonconstant truth tables.",
            CLASSIFY + "return bool(2 * flipped != target)",
        ),
        (
            "integer-result",
            "fail",
            "Return correct classifications as integers.",
            CLASSIFY + "return int(flipped in (0, target))",
        ),
        (
            "skip-wide",
            "fail",
            "Return False for all eight-input oracles only.",
            "if oracle.num_qubits == 9:\n    return False\n"
            + CLASSIFY
            + "return bool(flipped in (0, target))",
        ),
    ),
    36: (
        ("controlled-x", "pass", "Implement the input XOR action with controlled-X gates.", BV),
        (
            "phase-conjugation",
            "pass",
            "Conjugate controlled phase gates into a target XOR.",
            BV_PHASE,
        ),
        (
            "reversed-secret",
            "fail",
            "Apply left-to-right characters to ascending wire indices.",
            BV.replace("reversed(s)", "s"),
        ),
        (
            "reversed-control",
            "fail",
            "Modify an input with controls on the target.",
            BV.replace("qc.cx(qubit, len(s))", "qc.cx(len(s), qubit)"),
        ),
        (
            "fixed-width",
            "fail",
            "Always allocate seven wires.",
            BV.replace("QuantumCircuit(len(s) + 1)", "QuantumCircuit(7)"),
        ),
    ),
    65: (
        (
            "sdk",
            "pass",
            "Synthesize the documented forward transform.",
            SYNTH + "return synth_qft_full(n)",
        ),
        ("explicit", "pass", "Implement Fourier rotations and wire reversal explicitly.", FORWARD),
        (
            "fixed-width",
            "fail",
            "Return a width-three transform for every input.",
            SYNTH + "return synth_qft_full(3)",
        ),
        (
            "inverse-sign",
            "fail",
            "Use the negative exponent of the inverse transform.",
            SYNTH + "return synth_qft_full(n, inverse=True)",
        ),
        (
            "opaque-three-wire",
            "fail",
            "Preserve the width-three operator but use a three-wire primitive.",
            CIRCUIT
            + SYNTH
            + """from qiskit.quantum_info import Operator
if n != 3:
    return synth_qft_full(n)
qc = QuantumCircuit(n)
qc.unitary(Operator(synth_qft_full(n)).data.copy(), range(n))
return qc""",
        ),
        (
            "omit-reversal",
            "fail",
            "Omit the output wire reversal.",
            SYNTH + "return synth_qft_full(n, do_swaps=False)",
        ),
    ),
    78: (
        (
            "sdk",
            "pass",
            "Synthesize the inverse of the swapless forward transform.",
            SYNTH_INVERSE + "return qc",
        ),
        (
            "explicit",
            "pass",
            "Apply the inverse rotations in reverse order without SWAPs.",
            INVERSE,
        ),
        (
            "forward-sign",
            "fail",
            "Use the swapless forward transform.",
            SYNTH + "return synth_qft_full(num_qubits, do_swaps=False)",
        ),
        (
            "double-swap",
            "fail",
            "Insert two cancelling SWAP gates.",
            SYNTH_INVERSE + "if num_qubits >= 2:\n    qc.swap(0, 1)\n    qc.swap(0, 1)\nreturn qc",
        ),
        (
            "nonempty-zero",
            "fail",
            "Append an operation to the zero-width circuit.",
            SYNTH_INVERSE + "from qiskit.circuit.library import GlobalPhaseGate\n"
            "if num_qubits == 0:\n    qc.append(GlobalPhaseGate(0.1), [])\nreturn qc",
        ),
        (
            "reversed-order",
            "fail",
            "Reverse operand order while retaining the gate types.",
            CIRCUIT
            + SYNTH_INVERSE
            + "return QuantumCircuit(num_qubits).compose(qc, list(reversed(range(num_qubits))))",
        ),
    ),
}

REQUIREMENTS = {
    23: (
        ("width", "Return a three-qubit circuit", "constant-zero", "wrong-width"),
        (
            "input-preservation",
            "Qubits 0 and 1 are the preserved inputs",
            "constant-one",
            "modified-input",
        ),
        (
            "constancy",
            "XORs a single constant bit into the target",
            "constant-one",
            "conditional-target",
        ),
        ("phase", "compared up to one global phase", "constant-one", "relative-phase"),
    ),
    24: (
        (
            "constant",
            "Return True when the Boolean function is constant",
            "truth-table",
            "always-other",
        ),
        ("balanced", "and False otherwise.", "phase-kickback", "always-constant"),
        (
            "unbalanced",
            "Nonconstant oracles can be balanced or unbalanced.",
            "truth-table",
            "assume-balanced",
        ),
        ("boolean", "Return a Python or NumPy boolean.", "phase-kickback", "integer-result"),
        ("width", "one to eight input qubits", "truth-table", "skip-wide"),
    ),
    36: (
        (
            "width",
            "with len(s) input qubits and one final target qubit",
            "controlled-x",
            "fixed-width",
        ),
        (
            "action",
            "Preserve all input bits and XOR their dot product",
            "phase-conjugation",
            "reversed-control",
        ),
        (
            "ordering",
            "rightmost character of s corresponds to qubit 0",
            "controlled-x",
            "reversed-secret",
        ),
    ),
    65: (
        (
            "width",
            "return an n-qubit forward quantum Fourier transform circuit",
            "sdk",
            "fixed-width",
        ),
        ("sign", "exp(2*pi*i*r*c/D)", "explicit", "inverse-sign"),
        (
            "reversal",
            "Include any wire reversal required for that action.",
            "explicit",
            "omit-reversal",
        ),
        (
            "arity",
            "every unitary primitive must act on at most two qubits",
            "sdk",
            "opaque-three-wire",
        ),
    ),
    78: (
        ("sign", "exp(-2*pi*i*r*rev(c)/D)", "explicit", "forward-sign"),
        (
            "ordering",
            "rev(c) reverses the num_qubits bits of column index c",
            "explicit",
            "reversed-order",
        ),
        ("zero-width", "The zero-width transform is an empty circuit.", "sdk", "nonempty-zero"),
        ("no-swap", "must contain no Qiskit SWAP primitives.", "sdk", "double-swap"),
    ),
}

ARGUMENTS = {number: call for number, _, _, call in ALGORITHM_RECIPES.values()}


def probes(source):
    number = int(source.public.task_id.rsplit("/", 1)[-1])
    return tuple(
        Probe(name, expected, rationale, body_completion(source, ARGUMENTS[number], body))
        for name, expected, rationale, body in CONTROLS[number]
    )


if __name__ == "__main__":
    main(
        requirement_definitions=REQUIREMENTS,
        probes_for=probes,
        schema="frozen-oracle-fourier-controls-v1",
        script=Path(__file__),
        description=__doc__,
    )
