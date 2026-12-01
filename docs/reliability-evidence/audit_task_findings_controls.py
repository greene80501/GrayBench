"""Bind isolated controls to the published requirements for five known task defects."""

from pathlib import Path

from audit_circuit_synthesis_controls import main
from audit_published_test_differences import body_completion
from graybench.oracle_review import Probe
from task11_controls import probes as statevector_probes

CIRCUIT = "from qiskit import QuantumCircuit\n"


def preparation(width, operations):
    return CIRCUIT + f"qc = QuantumCircuit({width})\n{operations}\nreturn qc"


def dag(first, second, readout=None):
    registers = "3, 1" if readout is not None else "3"
    measurement = f"qc.measure({readout}, 0)\n" if readout is not None else ""
    return (
        CIRCUIT + "from qiskit.converters import circuit_to_dag\n"
        f"qc = QuantumCircuit({registers})\nqc.h({first})\nqc.cx({first}, {second})\n"
        f"{measurement}return circuit_to_dag(qc)"
    )


PROBES = {
    0: (
        "n_qubits",
        (
            (
                "constructor",
                "pass",
                "Build the requested width directly.",
                CIRCUIT + "return QuantumCircuit(n_qubits)",
            ),
            (
                "named-register",
                "pass",
                "Allocate a register of the requested width.",
                CIRCUIT + "from qiskit import QuantumRegister\n"
                "return QuantumCircuit(QuantumRegister(n_qubits, 'data')) "
                "if n_qubits else QuantumCircuit()",
            ),
            (
                "constant-three",
                "fail",
                "Always construct a three-qubit circuit.",
                CIRCUIT + "return QuantumCircuit(3)",
            ),
        ),
    ),
    6: (
        "num_qubits",
        (
            (
                "x-preparation",
                "pass",
                "Prepare basis index one with X on wire zero.",
                preparation("num_qubits", "qc.x(0)"),
            ),
            (
                "phase-conjugation",
                "pass",
                "Conjugate Z by H on wire zero.",
                preparation("num_qubits", "qc.h(0)\nqc.z(0)\nqc.h(0)"),
            ),
            (
                "fixed-width",
                "fail",
                "Always prepare a five-qubit register.",
                preparation("5", "qc.x(0)"),
            ),
            (
                "wrong-endian",
                "fail",
                "Prepare the highest rather than the lowest wire.",
                preparation("num_qubits", "qc.x(num_qubits - 1)"),
            ),
        ),
    ),
    26: (
        "",
        (
            ("unmeasured", "pass", "Prepare the requested pair without a readout.", dag(0, 1)),
            (
                "readout",
                "pass",
                "Prepare the pair from the other wire and then read qubit zero.",
                dag(1, 0, 0),
            ),
            (
                "wrong-pair-measured",
                "fail",
                "Historical wrong pair with a final readout.",
                dag(1, 2, 1),
            ),
            (
                "wrong-pair-unmeasured",
                "fail",
                "Change only the pair in the unmeasured construction.",
                dag(1, 2),
            ),
            (
                "wrong-readout",
                "fail",
                "Prepare the correct pair and read the wrong wire.",
                dag(1, 0, 1),
            ),
        ),
    ),
    110: (
        "circuit, n",
        (
            (
                "equivalent-copies",
                "pass",
                "Return the requested number of equivalent circuits.",
                "return [circuit.copy() for _ in range(n)]",
            ),
            (
                "different-syntax",
                "pass",
                "Preserve the operator with two cancelling X operations.",
                "result = []\nfor _ in range(n):\n    qc = circuit.copy()\n    qc.x(0)\n"
                "    qc.x(0)\n    result.append(qc)\nreturn result",
            ),
            (
                "empty-list",
                "fail",
                "Return an empty list even when a nonzero count is requested.",
                "return []",
            ),
            (
                "identity-list",
                "fail",
                "Return the requested count and width but wrong operators.",
                CIRCUIT + "return [QuantumCircuit(circuit.num_qubits) for _ in range(n)]",
            ),
        ),
    ),
}
STATEVECTOR_PROBES = frozenset(
    {"canonical", "operator-column", "fixed-upstream-example", "reversed-wires"}
)

NATIVE_WITNESSES = {
    0: {"constant-three": "pass"},
    6: {"fixed-width": "pass"},
    11: {"fixed-upstream-example": "pass"},
    26: {"unmeasured": "fail", "wrong-pair-measured": "pass"},
    110: {"empty-list": "pass"},
}
REQUIREMENTS = {
    0: (("requested-width", "given int 'n_qubits'", "named-register", "constant-three"),),
    6: (
        ("requested-width", "exactly num_qubits qubits", "x-preparation", "fixed-width"),
        (
            "basis-order",
            "basis index 1 in Qiskit's little-endian ordering",
            "phase-conjugation",
            "wrong-endian",
        ),
    ),
    11: (
        (
            "input-action",
            "representing its action on the all-zero computational basis state",
            "operator-column",
            "fixed-upstream-example",
        ),
        ("basis-order", "little-endian computational-basis order", "canonical", "reversed-wires"),
    ),
    26: (
        ("pair", "Bell state on qubits 0 and 1", "unmeasured", "wrong-pair-unmeasured"),
        (
            "readout",
            "An optional single terminal readout measures qubit 0 into classical bit 0.",
            "readout",
            "wrong-readout",
        ),
    ),
    110: (
        ("length", "list of exactly n QuantumCircuit objects", "equivalent-copies", "empty-list"),
        ("action", "must equal the original input's action", "different-syntax", "identity-list"),
    ),
}


def probes(source):
    number = int(source.public.task_id.rsplit("/", 1)[-1])
    if number == 11:
        return tuple(
            probe for probe in statevector_probes(source) if probe.name in STATEVECTOR_PROBES
        )
    arguments, cases = PROBES[number]
    return tuple(
        Probe(name, outcome, reason, body_completion(source, arguments, body))
        for name, outcome, reason, body in cases
    )


if __name__ == "__main__":
    main(
        requirement_definitions=REQUIREMENTS,
        probes_for=probes,
        schema="frozen-known-task-finding-controls-v1",
        script=Path(__file__),
        description=__doc__,
    )
