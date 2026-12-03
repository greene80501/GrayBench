"""Exercise the published Clifford phase tolerance in the Kyoto graph-state recipe."""

from pathlib import Path

from audit_circuit_synthesis_controls import main
from audit_published_test_differences import body_completion
from graybench.oracle_review import Probe


CLAUSE = "Each rotation angle theta must satisfy |exp(i*theta) - exp(i*k*pi/2)| <= 1e-10"
BODY = """from math import pi
from qiskit import QuantumCircuit
from qiskit_ibm_runtime.fake_provider import FakeKyoto
device = FakeKyoto()
edges = {tuple(sorted(pair)) for pair in device.coupling_map.get_edges()}
circuit = QuantumCircuit(device.num_qubits)
circuit.rz(pi / 2 + OFFSET, 0)
circuit.h(range(device.num_qubits))
for a, b in sorted(edges):
    circuit.h(b)
    circuit.cx(a, b)
    circuit.h(b)
return circuit"""


def probes(source):
    for name, offset, expected in (
        ("within-phase-tolerance", "5e-11", "pass"),
        ("outside-phase-tolerance", "5e-9", "fail"),
    ):
        completion = body_completion(source, "", BODY.replace("OFFSET", offset))
        yield Probe(name, expected, f"Numerical phase offset from pi/2 is {offset} radians.", completion)


if __name__ == "__main__":
    main(
        requirement_definitions={
            101: (("clifford-phase-distance", CLAUSE, "within-phase-tolerance", "outside-phase-tolerance"),)
        },
        probes_for=probes,
        schema="frozen-kyoto-phase-tolerance-controls-v1",
        script=Path(__file__),
        description=__doc__,
    )
