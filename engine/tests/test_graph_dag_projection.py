from copy import deepcopy

import pytest

from graybench.circuit_wire import WireError
from graybench.graph_limits import GraphLimits
from graybench.graph_wire import GraphArena


def arenas():
    return (
        GraphArena(side=side, session="dag-projection", limits=GraphLimits())
        for side in ("judge", "candidate")
    )


def dag_example():
    from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
    from qiskit.converters import circuit_to_dag

    q0, q1 = QuantumRegister(1, "signal"), QuantumRegister(2, "pairq")
    c0, c1 = ClassicalRegister(1, "flag"), ClassicalRegister(2, "out")
    circuit = QuantumCircuit(q0, q1, c0, c1, global_phase=0.42)
    circuit.rx(0.73, 2)
    circuit.cx(2, 0)
    circuit.barrier(2, 0)
    circuit.measure(0, 2)
    return circuit_to_dag(circuit)


def test_dag_projection_preserves_operations_registers_and_root_identity():
    from qiskit.converters import dag_to_circuit
    from qiskit.dagcircuit import DAGCircuit

    receiver, sender = arenas()
    original = dag_example()
    encoded = sender.snapshot({"a": original, "b": original}, sequence=1)
    result = receiver.commit(receiver.prepare(encoded, sequence=1))
    assert type(result["a"]) is DAGCircuit and result["a"] is result["b"]
    assert dag_to_circuit(result["a"]) == dag_to_circuit(original)
    assert [reg.name for reg in result["a"].qregs.values()] == ["signal", "pairq"]
    assert [reg.name for reg in result["a"].cregs.values()] == ["flag", "out"]


def test_dag_projection_rejects_invalid_operand_and_immutable_updates():
    receiver, sender = arenas()
    original = dag_example()
    encoded = sender.snapshot({"dag": original}, sequence=1)
    malformed = deepcopy(encoded)
    record = next(node for node in malformed["nodes"] if node["kind"] == "dag_projection")
    record["state"]["operations"][0]["qubits"] = [15]
    with pytest.raises(WireError, match="operand|range"):
        receiver.prepare(malformed, sequence=1)
    receiver.commit(receiver.prepare(encoded, sequence=1))
    original.global_phase = 0.51
    with pytest.raises(WireError, match="immutable"):
        receiver.prepare(sender.snapshot({"dag": original}, sequence=2), sequence=2)
