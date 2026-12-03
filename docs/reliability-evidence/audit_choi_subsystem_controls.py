"""Bind Task 108 channel and qubit-subsystem controls to frozen Protected plans."""

from pathlib import Path

from audit_circuit_synthesis_controls import main
from audit_published_test_differences import body_completion
from graybench.oracle_review import Probe
from task108_protected_graph import DIRECT
from task108_protected_graph import probes as original_probes

GROUPED_CHANNEL = """from qiskit.quantum_info import Choi

def initialize_adjoint_and_compose(data1, data2):
    first, second = Choi(data1), Choi(data2)
    size = first.dim[0]
    grouped = Choi(first.data, input_dims=(size,), output_dims=(size,))
    return grouped, first.adjoint(), first.compose(second)
"""

DIMENSIONS = """from qiskit.quantum_info import Choi
first, second = Choi(data1), Choi(data2)
size = first.dim[0]
qubits = (2,) * (size.bit_length() - 1)
adjoint, composed = first.adjoint(), first.compose(second)"""

CONTROLS = (
    (
        "explicit-qubit-dimensions",
        "pass",
        "Label both sides of all three returned maps as qubit subsystems.",
        DIMENSIONS + "\nreturn tuple(Choi(item.data, input_dims=qubits, output_dims=qubits) "
        "for item in (first, adjoint, composed))",
    ),
    (
        "grouped-adjoint-input",
        "fail",
        "Keep the adjoint data but change its input to one subsystem.",
        DIMENSIONS + "\nadjoint = Choi(adjoint.data, input_dims=(size,), output_dims=qubits)"
        "\nreturn first, adjoint, composed",
    ),
    (
        "grouped-composition-output",
        "fail",
        "Keep the composition data but change its output to one subsystem.",
        DIMENSIONS + "\ncomposed = Choi(composed.data, input_dims=qubits, output_dims=(size,))"
        "\nreturn first, adjoint, composed",
    ),
    (
        "change-input-before-use",
        "fail",
        "Compute from data1 after changing it instead of preserving the original value.",
        "from qiskit.quantum_info import Choi\ndata1[:] = 0\n"
        + DIRECT
        + "return first, adjoint, composed",
    ),
)

REQUIREMENTS = {
    108: (
        ("return-count", "return exactly three Qiskit Choi values", "direct", "wrong-count"),
        ("first-channel", "the map represented by data1", "direct", "zero-first"),
        ("adjoint", "its channel adjoint", "superop-product", "matrix-adjoint"),
        (
            "composition-order",
            "composition applying data1 first and data2 second",
            "superop-product",
            "reverse-order",
        ),
        ("finite-values", "finite entries.", "direct", "nonfinite"),
        (
            "tolerance",
            "absolute tolerance 1e-8 and relative tolerance 1e-10",
            "within-tolerance",
            "outside-tolerance",
        ),
        (
            "original-inputs",
            "Inputs may be modified, but results must describe their original values.",
            "mutate-inputs",
            "change-input-before-use",
        ),
        (
            "input-subsystems",
            "input_dims() and output_dims() must each be a tuple of n entries equal to 2.",
            "explicit-qubit-dimensions",
            "grouped-adjoint-input",
        ),
        (
            "output-subsystems",
            "input_dims() and output_dims() must each be a tuple of n entries equal to 2.",
            "explicit-qubit-dimensions",
            "grouped-composition-output",
        ),
    ),
}


def probes(source):
    extra = (
        Probe(name, expected, reason, body_completion(source, "data1, data2", body))
        for name, expected, reason, body in CONTROLS
    )
    return (
        *original_probes(source),
        *extra,
        Probe(
            "grouped-first-channel",
            "fail",
            "Preserve all matrix entries while labeling the first map as a single subsystem.",
            GROUPED_CHANNEL,
        ),
    )


if __name__ == "__main__":
    main(
        requirement_definitions=REQUIREMENTS,
        probes_for=probes,
        schema="frozen-choi-subsystem-controls-v1",
        script=Path(__file__),
        description=__doc__,
    )
