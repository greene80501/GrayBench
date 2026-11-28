"""Immutable value projection for bounded circuit DAG results."""

from dataclasses import dataclass

from graybench.circuit_wire import WireError, WireLimitError, fields, integer, number
from graybench.graph_circuit import CIRCUIT_CODECS, bit_state, restore_bit, validate_bit
from graybench.graph_packed import standards
from graybench.graph_symbolic import name_value
from graybench.scientific_wire import array_record, decode_array

MAX_WIRES = 16
MAX_OPERATIONS = 128
MAX_MATRIX_BYTES = 16 * 16 * 16
REGISTER = CIRCUIT_CODECS["qiskit_register"]
OP_FIELDS = {"kind", "name", "qubits", "clbits", "params", "label"}
STATE_FIELDS = {"qubits", "clbits", "qregs", "cregs", "phase", "operations"}


def bit_key(record):
    return tuple(record[field] for field in ("family", "name", "size", "index"))


def wires(rows, families):
    if type(rows) is not list or len(rows) > MAX_WIRES:
        raise WireLimitError("Invalid or excessive DAG wire count")
    keys = set()
    for bit in rows:
        validate_bit(bit)
        if bit["family"] not in families or bit_key(bit) in keys:
            raise WireError("Invalid or duplicate DAG wire")
        keys.add(bit_key(bit))
    return keys


def validate_registers(rows, known, families):
    if type(rows) is not list or len(rows) > MAX_WIRES:
        raise WireLimitError("Invalid or excessive DAG register count")
    names = set()
    for register in rows:
        REGISTER.validate(register, {})
        family, name, size = (
            register["family"],
            register["name"],
            integer(register["size"], MAX_WIRES),
        )
        if family not in families or name in names:
            raise WireError("Invalid or duplicate DAG register")
        names.add(name)
        bits = register["bits"]
        members = (
            tuple((family, name, size, index) for index in range(size))
            if bits is None
            else tuple(bit_key(bit) for bit in bits)
        )
        if len(set(members)) != size or not set(members) <= known:
            raise WireError("DAG register references an invalid member")


def validate_operands(indices, width):
    if type(indices) is not list or len(indices) > width:
        raise WireError("Invalid DAG operand list")
    if any(integer(index, MAX_WIRES) >= width for index in indices):
        raise WireError("DAG operand out of range")
    if len(set(indices)) != len(indices):
        raise WireError("Duplicate DAG operand")


def matrix_value(record):
    import numpy as np

    width = len(record["qubits"])
    if not 1 <= width <= 4:
        raise WireLimitError("DAG matrix gate exceeds width limit")
    matrix = decode_array(record["matrix"], byte_limit=MAX_MATRIX_BYTES)
    if matrix.dtype.kind != "c" or matrix.dtype.itemsize != 16 or matrix.shape != (2**width,) * 2:
        raise WireError("Invalid DAG unitary matrix dimensions")
    if not np.isfinite(matrix).all() or not np.allclose(
        matrix.conj().T @ matrix, np.eye(2**width), atol=1e-10, rtol=0
    ):
        raise WireError("Expected a finite DAG unitary matrix")
    return matrix


def validate_operation(record, qwidth, cwidth):
    if type(record) is not dict or type(record.get("kind")) is not str:
        raise WireError("Invalid DAG operation record")
    kind = record["kind"]
    fields(record, OP_FIELDS | ({"matrix"} if kind == "matrix" else set()))
    name = record["name"]
    if type(name) is not str:
        raise WireError("Invalid DAG operation name")
    if record["label"] is not None:
        name_value(record["label"])
    q, c, params = record["qubits"], record["clbits"], record["params"]
    validate_operands(q, qwidth)
    validate_operands(c, cwidth)
    if type(params) is not list or len(params) > 16:
        raise WireError("Invalid DAG parameter list")
    for parameter in params:
        number(parameter)
    if kind == "standard":
        spec = standards().get(name)
        if spec is not None and len(q) == spec[1] and not c and len(params) == spec[2]:
            return
    elif kind == "measure" and name == "measure" and len(q) == len(c) == 1 and not params:
        return
    elif kind == "barrier" and name == "barrier" and q and not c and not params:
        return
    elif kind == "matrix" and name == "unitary" and not c and not params:
        matrix_value(record)
        return
    raise WireError("Unsupported DAG operation or operand arity")


@dataclass(frozen=True)
class DagProjectionCodec:
    kind: str = "dag_projection"
    immutable: bool = True

    def matches(self, value):
        from qiskit.dagcircuit import DAGCircuit

        return type(value) is DAGCircuit

    def state(self, value, ref):
        from qiskit.circuit import Barrier, Measure
        from qiskit.circuit.library import UnitaryGate
        from qiskit.converters import dag_to_circuit
        from qiskit.dagcircuit.exceptions import DAGCircuitError
        from qiskit.exceptions import QiskitError

        if value.num_vars or value.num_stretches:
            raise WireError("DAG variables require a different graph representation")
        try:
            if (
                value.num_qubits() > MAX_WIRES
                or value.num_clbits() > MAX_WIRES
                or value.size() > MAX_OPERATIONS
            ):
                raise WireLimitError("DAG projection exceeds its resource limit")
            data = dag_to_circuit(value, copy_operations=False)._data
            intrinsic = data.copy_empty_like()
            qmap = {bit: position for position, bit in enumerate(intrinsic.qubits)}
            cmap = {bit: position for position, bit in enumerate(intrinsic.clbits)}
            result = {
                "qubits": [bit_state(bit) for bit in intrinsic.qubits],
                "clbits": [bit_state(bit) for bit in intrinsic.clbits],
                "qregs": [REGISTER.state(reg, ref) for reg in intrinsic.qregs],
                "cregs": [REGISTER.state(reg, ref) for reg in intrinsic.cregs],
                "phase": number(data.global_phase),
                "operations": [],
            }
            for item in data:
                record = {
                    "name": item.name,
                    "qubits": [qmap[bit] for bit in item.qubits],
                    "clbits": [cmap[bit] for bit in item.clbits],
                    "label": item.label,
                }
                op = item.operation
                if type(op) in (Measure, type(Measure())):
                    kind = "measure"
                elif type(op) is Barrier:
                    kind = "barrier"
                elif item.is_standard_gate():
                    kind = "standard"
                elif type(op) is UnitaryGate:
                    kind = "matrix"
                    record["matrix"] = array_record(item.matrix, byte_limit=MAX_MATRIX_BYTES)
                else:
                    raise WireError("Unsupported operation in DAG projection")
                record["params"] = [] if kind == "matrix" else [number(p) for p in item.params]
                result["operations"].append({**record, "kind": kind})
            return result
        except (
            AttributeError,
            TypeError,
            ValueError,
            OverflowError,
            QiskitError,
            DAGCircuitError,
        ) as exc:
            if isinstance(exc, WireError):
                raise
            raise WireError("Invalid DAG projection") from exc

    def validate(self, state, index):
        fields(state, STATE_FIELDS)
        qbits = wires(state["qubits"], {"q", "a"})
        cbits = wires(state["clbits"], {"c"})
        validate_registers(state["qregs"], qbits, {"q", "a"})
        validate_registers(state["cregs"], cbits, {"c"})
        number(state["phase"])
        operations = state["operations"]
        if type(operations) is not list or len(operations) > MAX_OPERATIONS:
            raise WireLimitError("Invalid or excessive DAG operation count")
        for record in operations:
            validate_operation(record, len(qbits), len(cbits))

    def allocate(self, state, index):
        from qiskit import QuantumCircuit
        from qiskit.circuit import Barrier, CircuitInstruction, Measure
        from qiskit.circuit.library import UnitaryGate
        from qiskit.converters import circuit_to_dag
        from qiskit.exceptions import QiskitError

        qbits = [restore_bit(bit) for bit in state["qubits"]]
        cbits = [restore_bit(bit) for bit in state["clbits"]]
        try:
            circuit = QuantumCircuit(qbits + cbits, global_phase=state["phase"])
            for row in state["qregs"] + state["cregs"]:
                circuit.add_register(REGISTER.allocate(row, index))
            for op in state["operations"]:
                q = [qbits[i] for i in op["qubits"]]
                c = [cbits[i] for i in op["clbits"]]
                kind = op["kind"]
                if kind == "standard":
                    circuit._data.append(
                        CircuitInstruction.from_standard(
                            standards()[op["name"]][0], q, op["params"], label=op["label"]
                        )
                    )
                elif kind == "measure":
                    circuit.append(Measure(label=op["label"]), q, c)
                elif kind == "barrier":
                    circuit.append(Barrier(len(q), label=op["label"]), q)
                else:
                    circuit.append(UnitaryGate(matrix_value(op), label=op["label"]), q)
            return circuit_to_dag(circuit, copy_operations=False)
        except (TypeError, ValueError, OverflowError, QiskitError) as exc:
            if isinstance(exc, WireError):
                raise
            raise WireError("Invalid DAG reconstruction") from exc

    def tokens(self, state):
        return ()

    def validate_update(self, previous, state):
        pass  # The arena compares immutable states before reconstruction.

    def inline_matrix_bytes(self, state):
        return sum(
            16 * 4 ** len(op["qubits"]) for op in state["operations"] if op["kind"] == "matrix"
        )

    def array_bytes(self, state):
        return self.inline_matrix_bytes(state)

    def matrix_refs(self, state):
        return ()
