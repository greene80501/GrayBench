"""Evaluate the bounded serialized operations consumed by Aer quantum noise."""

import math

from graybench.circuit_wire import WireError, WireLimitError, number
from graybench.graph_packed import standards

MAX_BRANCHES = 256
MAX_INSTRUCTIONS = 1024
STANDARD_NAMES = frozenset(
    {
        "id",
        "x",
        "y",
        "z",
        "h",
        "s",
        "sdg",
        "t",
        "tdg",
        "sx",
        "sxdg",
        "rx",
        "ry",
        "rz",
        "p",
        "u",
        "cx",
        "cy",
        "cz",
        "swap",
        "cp",
        "rxx",
        "ryy",
        "rzz",
        "rzx",
    }
)


def aer_error_superop(error, width):
    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.circuit import CircuitInstruction
    from qiskit.circuit.library import PauliGate, UnitaryGate
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Kraus, SuperOp

    if not 1 <= width <= 2:
        raise WireError("Invalid Aer error width")
    circuits = error.circuits
    if (
        len(circuits) > MAX_BRANCHES
        or sum(len(circuit.data) for circuit in circuits) > MAX_INSTRUCTIONS
    ):
        raise WireLimitError("Aer error exceeds branch or instruction bounds")
    payload = error.to_dict()
    branches = payload["instructions"]
    probabilities = payload["probabilities"]
    if (
        type(branches) is not list
        or len(branches) != len(probabilities)
        or not 1 <= len(branches) <= MAX_BRANCHES
        or any(type(branch) is not list for branch in branches)
        or sum(map(len, branches)) > MAX_INSTRUCTIONS
    ):
        raise WireError("Invalid serialized Aer error branches")
    probabilities = [number(float(prob)) for prob in probabilities]
    if any(prob < 0 or prob > 1 for prob in probabilities) or not math.isclose(
        math.fsum(probabilities), 1.0, abs_tol=1e-10, rel_tol=0
    ):
        raise WireError("Invalid Aer error probabilities")
    gate_registry = standards()

    def append(circuit, row):
        if type(row) is not dict or set(row) - {"name", "qubits", "params"}:
            raise WireError("Unsupported serialized Aer operation fields")
        name, qubits, params = row.get("name"), row.get("qubits"), row.get("params", [])
        if type(name) is not str or type(qubits) is not list or not 1 <= len(qubits) <= width:
            raise WireError("Invalid serialized Aer operation")
        if (
            any(type(qubit) is not int or not 0 <= qubit < width for qubit in qubits)
            or len(set(qubits)) != len(qubits)
            or type(params) is not list
        ):
            raise WireError("Invalid serialized Aer operands")
        if name in STANDARD_NAMES and name in gate_registry:
            standard, n_qubits, n_params = gate_registry[name]
            if (len(qubits), len(params)) != (n_qubits, n_params):
                raise WireError("Incorrect Aer standard operation arity")
            item = CircuitInstruction.from_standard(
                standard,
                [circuit.qubits[qubit] for qubit in qubits],
                [number(float(param)) for param in params],
            )
            circuit._data.append(item)
        elif name == "reset" and len(qubits) == 1 and not params:
            circuit.reset(qubits[0])
        elif name == "pauli" and len(params) == 1 and type(params[0]) is str:
            label = params[0]
            if len(label) != len(qubits) or any(letter not in "IXYZ" for letter in label):
                raise WireError("Invalid Aer Pauli label")
            circuit.append(PauliGate(label), qubits)
        elif name in ("unitary", "kraus"):
            if not 1 <= len(params) <= (1 if name == "unitary" else 16):
                raise WireError("Invalid Aer matrix count")
            shape = (1 << len(qubits),) * 2
            matrices = [np.asarray(param, dtype=complex) for param in params]
            if any(matrix.shape != shape or not np.isfinite(matrix).all() for matrix in matrices):
                raise WireError("Invalid serialized Aer operation matrix")
            if name == "unitary":
                circuit.append(UnitaryGate(matrices[0]), qubits)
            else:
                kraus = Kraus(matrices)
                if not kraus.is_cptp():
                    raise WireError("Aer Kraus operation must be trace preserving")
                circuit.append(kraus.to_instruction(), qubits)
        else:
            raise WireError(f"Unsupported serialized Aer operation {name!r}")

    # Serialize by operation name and parameters, just as Aer does. In particular,
    # Qiskit definitions and outer circuit names do not change a noise instruction.
    action = np.zeros((4**width, 4**width), dtype=complex)
    try:
        for probability, steps in zip(probabilities, branches, strict=True):
            branch = QuantumCircuit(width)
            for operation in steps:
                append(branch, operation)
            action += probability * SuperOp(branch).data
    except (TypeError, ValueError, QiskitError) as exc:
        if isinstance(exc, WireError):
            raise
        raise WireError("Invalid serialized Aer noise channel") from exc
    return action
