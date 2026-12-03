"""Qualify selected requirements of the four Protected rotation tasks."""

from pathlib import Path

from audit_circuit_synthesis_controls import change, main
from audit_published_test_differences import body_completion
from graybench.oracle_review import Probe


SYMBOLIC_RX = """from qiskit import QuantumCircuit, QuantumRegister
from qiskit.circuit import Parameter
from qiskit.circuit.library import RXGate
theta = Parameter("theta")
circuit = QuantumCircuit(QuantumRegister(1, "renamed"))
circuit.barrier()
circuit.append(RXGate(theta), [0])
circuit.global_phase = 0.23
return circuit"""

WRAPPED_RX = """from qiskit import QuantumCircuit
from qiskit.circuit import Parameter
inner = QuantumCircuit(1, name="rotation")
inner.rx(Parameter("theta"), 0)
for level in range(8):
    outer = QuantumCircuit(1, name=f"wrapper_{level}")
    outer.append(inner.to_gate(), [0])
    inner = outer
return inner"""

OPTIONAL_RX = """from qiskit import QuantumCircuit
from qiskit.circuit import Parameter
from qiskit.circuit.library import RXGate
angle = Parameter("theta") if value is None else float(value)
circuit = QuantumCircuit(1)
circuit.append(RXGate(angle), [0])
return circuit"""

BIND_AFTER_BUILDING = """from qiskit import QuantumCircuit
from qiskit.circuit import Parameter
theta = Parameter("theta")
circuit = QuantumCircuit(1)
circuit.rx(theta, 0)
circuit.barrier()
return circuit if value is None else circuit.assign_parameters({theta: value})"""

EULER = """from math import pi
from qiskit import QuantumCircuit
circuit = QuantumCircuit(1)
circuit.rz(pi / 2, 0)
circuit.ry(pi / 2, 0)
circuit.rz(pi / 2, 0)
circuit.global_phase = 0.23
return circuit"""

DENSE = """import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit.library import UnitaryGate
i = np.exp(1j * np.pi / 2)
matrix = np.array([[1, -i], [i, i * i]]) / np.sqrt(2)
circuit = QuantumCircuit(1)
circuit.append(UnitaryGate(matrix), [0])
return circuit"""

CONTROLLED = """from qiskit import QuantumCircuit, QuantumRegister
from qiskit.circuit.library import CRYGate, CRZGate, HGate
circuit = QuantumCircuit(QuantumRegister(2, "renamed"))
circuit.append(HGate(), [0])
circuit.append(CRZGate(theta), [0, 1])
circuit.append(HGate(), [1])
circuit.append(CRYGate(theta), [1, 0])
return circuit"""

WRAPPED_CONTROLLED = """from qiskit import QuantumCircuit
inner = QuantumCircuit(2, name="controlled_rotations")
inner.h(0)
inner.crz(theta, 0, 1)
inner.barrier()
inner.h(1)
inner.cry(theta, 1, 0)
outer = QuantumCircuit(2)
outer.append(inner.to_instruction(), [0, 1])
outer.global_phase = 0.23
return outer"""


REQUIREMENTS = {
    7: (
        ("rotation-axis", "standard RX on qubit 0", "explicit-rx", "wrong-axis"),
        ("parameter-name", "named theta", "explicit-rx", "misnamed-parameter"),
        ("symbolic-angle", "Its angle must equal", "explicit-rx", "scaled-parameter"),
        ("unbound-parameter", "sole unbound Qiskit parameter", "explicit-rx", "bound-angle"),
        ("wrapper-depth", "At most eight wrapper levels", "eight-level-wrapper", "nine-level-wrapper"),
        ("classical-bits", "with no classical bits", "explicit-rx", "classical-bit"),
    ),
    8: (
        ("default-angle", "When value is omitted or None", "bind-after-building", "bind-default"),
        ("zero-angle", "including zero and negative values", "select-angle", "skip-zero"),
        ("negative-angle", "including zero and negative values", "select-angle", "absolute-value"),
        ("numeric-tolerance", "absolute tolerance 1e-12", "inside-tolerance", "outside-tolerance"),
        ("unbound-parameter", "return a circuit with no unbound parameters", "bind-after-building", "ignore-value"),
    ),
    13: (
        ("full-operator", "Compare the full complex operator", "dense-unitary", "flip-second-column"),
        ("rotation-angle", "implements U(pi/2, pi/2, pi/2)", "euler-decomposition", "wrong-euler-angle"),
        ("numeric-unbound", "with no unbound parameters", "euler-decomposition", "unbound-euler-angle"),
        ("classical-bits", "with no classical bits", "euler-decomposition", "classical-bit"),
    ),
    38: (
        ("noncommuting-order", "in that order", "explicit-controlled", "reorder-h-and-crz"),
        ("control-direction", "CRY from qubit 1 to 0", "wrapped-controlled", "reverse-cry-wires"),
        ("closed-control", "Each control activates on one.", "explicit-controlled", "open-control"),
        ("rz-angle", "Both rotation angles must equal", "explicit-controlled", "flip-rz-angle"),
        ("ry-angle", "Both rotation angles must equal", "wrapped-controlled", "flip-ry-angle"),
        ("numeric-tolerance", "absolute tolerance 1e-12", "inside-tolerance", "outside-tolerance"),
    ),
}


def probes(source):
    number = int(source.public.task_id.rsplit("/", 1)[-1])
    if number == 7:
        args = ""
        cases = (
            ("explicit-rx", "pass", "A renamed register, barrier and numeric phase are allowed.", SYMBOLIC_RX),
            ("eight-level-wrapper", "pass", "Exactly eight plain wrappers are allowed.", WRAPPED_RX),
            ("wrong-axis", "fail", "The Y rotation has a different axis.",
             change(SYMBOLIC_RX, "RXGate(theta)", "RYGate(theta)").replace("import RXGate", "import RYGate")),
            ("misnamed-parameter", "fail", "The sole parameter must be named theta.",
             change(SYMBOLIC_RX, 'Parameter("theta")', 'Parameter("phi")')),
            ("scaled-parameter", "fail", "An angle of twice theta is a different function.",
             change(SYMBOLIC_RX, "RXGate(theta)", "RXGate(2 * theta)")),
            ("bound-angle", "fail", "A fixed angle leaves no free parameter.",
             change(SYMBOLIC_RX, "RXGate(theta)", "RXGate(0.23)")),
            ("nine-level-wrapper", "fail", "Nine wrappers exceed the declared limit.",
             change(WRAPPED_RX, "range(8)", "range(9)")),
            ("classical-bit", "fail", "The requested circuit has zero classical bits.",
             change(SYMBOLIC_RX, 'QuantumCircuit(QuantumRegister(1, "renamed"))', "QuantumCircuit(1, 1)")),
        )
    elif number == 8:
        args = "value=None"
        cases = (
            ("select-angle", "pass", "Select a numeric or free angle before adding the gate.", OPTIONAL_RX),
            ("bind-after-building", "pass", "Binding Qiskit's parameter after construction gives the same operation.",
             BIND_AFTER_BUILDING),
            ("inside-tolerance", "pass", "A numeric perturbation remains inside the absolute tolerance.",
             change(OPTIONAL_RX, "float(value)", "float(value) + 5e-13")),
            ("outside-tolerance", "fail", "A numeric perturbation exceeds the absolute tolerance.",
             change(OPTIONAL_RX, "float(value)", "float(value) + 2e-12")),
            ("bind-default", "fail", "Omitting the value or passing None must retain a free parameter.",
             change(OPTIONAL_RX, 'Parameter("theta") if value is None', "0.0 if value is None")),
            ("skip-zero", "fail", "A supplied zero is numeric and still requires a bound RX.",
             change(OPTIONAL_RX, "if value is None", "if not value")),
            ("absolute-value", "fail", "A negative supplied angle retains its sign.",
             change(OPTIONAL_RX, "float(value)", "abs(float(value))")),
            ("ignore-value", "fail", "A supplied number must bind the gate.",
             change(OPTIONAL_RX, 'Parameter("theta") if value is None else float(value)', 'Parameter("theta")')),
        )
    elif number == 13:
        args = ""
        cases = (
            ("euler-decomposition", "pass", "RZ, RY, RZ has the specified operator up to global phase.", EULER),
            ("dense-unitary", "pass", "The independently constructed matrix is an allowed gate.", DENSE),
            ("flip-second-column", "fail", "The change preserves action on zero but changes action on one.",
             change(DENSE, "UnitaryGate(matrix)", "UnitaryGate(matrix @ np.diag([1, -1]))")),
            ("wrong-euler-angle", "fail", "The middle rotation changes the complete operator.",
             change(EULER, "circuit.ry(pi / 2, 0)", "circuit.ry(pi / 3, 0)")),
            ("unbound-euler-angle", "fail", "The fixed rotation cannot retain an unbound angle.",
             change(EULER, "circuit.ry(pi / 2, 0)",
                    'from qiskit.circuit import Parameter\ncircuit.ry(Parameter("theta"), 0)')),
            ("classical-bit", "fail", "The requested circuit has zero classical bits.",
             change(EULER, "QuantumCircuit(1)", "QuantumCircuit(1, 1)")),
        )
    else:
        assert number == 38
        args = "theta"
        cases = (
            ("explicit-controlled", "pass", "Explicit standard gates keep the declared operands and order.", CONTROLLED),
            ("wrapped-controlled", "pass", "The same operations can sit inside an allowed plain wrapper.",
             WRAPPED_CONTROLLED),
            ("inside-tolerance", "pass", "The CRY angle differs by less than the declared tolerance.",
             change(CONTROLLED, "CRYGate(theta)", "CRYGate(theta + 5e-13)")),
            ("outside-tolerance", "fail", "The CRY angle differs by more than the declared tolerance.",
             change(CONTROLLED, "CRYGate(theta)", "CRYGate(theta + 2e-12)")),
            ("reorder-h-and-crz", "fail", "H on wire one and the CRZ act in the wrong order.",
             change(CONTROLLED, "circuit.append(CRZGate(theta), [0, 1])\ncircuit.append(HGate(), [1])",
                    "circuit.append(HGate(), [1])\ncircuit.append(CRZGate(theta), [0, 1])")),
            ("reverse-cry-wires", "fail", "The CRY must control from wire one.",
             change(CONTROLLED, "CRYGate(theta), [1, 0]", "CRYGate(theta), [0, 1]")),
            ("open-control", "fail", "The control must activate on one.",
             change(CONTROLLED, "CRZGate(theta)", "CRZGate(theta, ctrl_state=0)")),
            ("flip-rz-angle", "fail", "The first rotation must preserve the angle's sign.",
             change(CONTROLLED, "CRZGate(theta)", "CRZGate(-theta)")),
            ("flip-ry-angle", "fail", "The second rotation must preserve the angle's sign.",
             change(WRAPPED_CONTROLLED, "inner.cry(theta, 1, 0)", "inner.cry(-theta, 1, 0)")),
        )
    return tuple(
        Probe(name, outcome, rationale, body_completion(source, args, body))
        for name, outcome, rationale, body in cases
    )


if __name__ == "__main__":
    main(
        requirement_definitions=REQUIREMENTS,
        probes_for=probes,
        schema="frozen-rotation-controls-v1",
        script=Path(__file__),
        description=__doc__,
    )
