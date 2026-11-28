"""Bounded, immutable projections for hardware and Aer noise values."""

import json
import math
import sys
from dataclasses import dataclass

from graybench.circuit_wire import WireError, WireLimitError, fields, integer, number
from graybench.graph_aer_channels import aer_error_superop
from graybench.graph_symbolic import name_value
from graybench.scientific_wire import array_record, decode_array

MAX_QUBITS = 256
MAX_ROWS = 512
CHANNEL_BYTES = 16 * 16 * 16


def bounded(rows, maximum=MAX_ROWS):
    if type(rows) is not list or len(rows) > maximum:
        raise WireLimitError("Invalid or excessive backend projection rows")
    return rows


def positions(value, *, width=None):
    bounded(value, MAX_QUBITS)
    for qubit in value:
        integer(qubit, MAX_QUBITS - 1)
    if (width is not None and len(value) != width) or len(set(value)) != len(value):
        raise WireError("Invalid projected qubit positions")
    return tuple(value)


def names(value):
    for name in bounded(value):
        name_value(name)
    if value != sorted(set(value)):
        raise WireError("Projected names must be sorted and distinct")


def finite_property(value):
    return None if value is None else number(value)


@dataclass(frozen=True)
class BackendProjection:
    kind: str
    _data: bytes

    def record(self):
        return json.loads(self._data)


class BackendProjectionCodec:
    immutable = True

    def matches(self, value):
        if type(value) is BackendProjection:
            return value.kind == self.kind
        return self.matches_native(value)

    def state(self, value, ref):
        if type(value) is BackendProjection:
            return value.record()
        try:
            return self.capture(value)
        except (AttributeError, TypeError, ValueError, ArithmeticError) as exc:
            if isinstance(exc, WireError):
                raise
            raise WireError("Invalid native backend projection") from exc

    def snapshot_native(self, value):
        if type(value) is BackendProjection:
            return value
        state = self.state(value, None)
        self.validate(state, {})
        return self.allocate(state, {})

    def allocate(self, state, index):
        raw = json.dumps(
            state, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        ).encode("ascii")
        return BackendProjection(self.kind, raw)

    def tokens(self, state):
        return ()

    def validate_update(self, previous, state):
        pass  # The graph arena compares immutable wire states before reconstruction.

    def array_bytes(self, state):
        return 0

    def matrix_refs(self, state):
        return ()


class CouplingMapCodec(BackendProjectionCodec):
    kind = "coupling_map_projection"

    def matches_native(self, value):
        from qiskit.transpiler import CouplingMap

        return type(value) is CouplingMap

    def capture(self, value):
        edges = value.graph.edge_list()
        nodes = value.graph.node_indices()
        if len(edges) > MAX_ROWS or len(nodes) > MAX_QUBITS:
            raise WireLimitError("Coupling map exceeds projection bounds")
        return {"vertices": sorted(nodes), "edges": sorted(map(list, edges))}

    def validate(self, state, index):
        fields(state, {"vertices", "edges"})
        vertices = positions(state["vertices"])
        known = set(vertices)
        edges = bounded(state["edges"])
        for edge in edges:
            bounded(edge, 2)
            if len(edge) != 2 or any(
                type(qubit) is not int or qubit not in known for qubit in edge
            ):
                raise WireError("Invalid directed coupling edge")
        if list(vertices) != sorted(vertices) or edges != sorted(edges):
            raise WireError("Coupling projection ordering is invalid")


class TargetCodec(BackendProjectionCodec):
    kind = "target_projection"

    def matches_native(self, value):
        from qiskit.transpiler import Target

        return type(value) is Target

    def capture(self, value):
        from qiskit.circuit import Parameter
        from qiskit.circuit.library import CXGate, UGate, XGate
        from qiskit.transpiler import InstructionProperties

        rows = []
        if len(value.operation_names) > MAX_ROWS:
            raise WireLimitError("Target exceeds projection bounds")
        for name in sorted(value.operation_names):
            gate = value.operation_from_name(name)
            role = "other"
            if type(gate) is UGate and (gate.name, gate.num_qubits, gate.num_clbits) == ("u", 1, 0):
                role = "u"
            if (
                isinstance(gate, CXGate)
                and gate.base_class is CXGate
                and (gate.name, gate.num_qubits, gate.num_clbits) == ("cx", 2, 0)
                and gate.num_ctrl_qubits == gate.ctrl_state == 1
                and isinstance(gate.base_gate, XGate)
                and gate.base_gate.base_class is XGate
                and (gate.base_gate.name, gate.base_gate.num_qubits, gate.base_gate.num_clbits)
                == ("x", 1, 0)
                and not gate.base_gate.params
            ):
                role = "cx"
            raw_params = [] if isinstance(gate, type) else getattr(gate, "params", [])
            if len(raw_params) > 32:
                raise WireLimitError("Target parameter count exceeds projection bounds")
            symbols = [param.uuid for param in raw_params if type(param) is Parameter]
            independent = len(set(symbols)) == len(symbols)
            params = [
                param.name if independent and type(param) is Parameter else None
                for param in raw_params
            ]
            placements = value[name]
            if len(rows) + len(placements) > MAX_ROWS:
                raise WireLimitError("Target exceeds projection bounds")
            for qargs, props in sorted(
                placements.items(), key=lambda entry: () if entry[0] is None else entry[0]
            ):
                if props is not None and type(props) is not InstructionProperties:
                    raise WireError("Unsupported target properties")
                rows.append(
                    {
                        "name": name,
                        "role": role,
                        "qargs": None if qargs is None else list(qargs),
                        "params": params,
                        "duration": None if props is None else props.duration,
                        "error": None if props is None else props.error,
                    }
                )
        return {"width": value.num_qubits, "placements": rows}

    def validate(self, state, index):
        fields(state, {"width", "placements"})
        width = integer(state["width"], MAX_QUBITS)
        keys = []
        for row in bounded(state["placements"]):
            fields(row, {"name", "role", "qargs", "params", "duration", "error"})
            name = name_value(row["name"])
            if row["role"] not in ("u", "cx", "other"):
                raise WireError("Unsupported target gate role")
            qargs = () if row["qargs"] is None else positions(row["qargs"])
            if any(qubit >= width for qubit in qargs):
                raise WireError("Target operand outside the declared width")
            keys.append((name, qargs))
            for param in bounded(row["params"], 32):
                if param is not None:
                    name_value(param)
            finite_property(row["duration"])
            finite_property(row["error"])
        if keys != sorted(set(keys)):
            raise WireError("Invalid or duplicate target placement")


def channel_matrix(row, *, quantum):
    import numpy as np

    width = integer(row["width"], 2)
    if not width:
        raise WireError("Noise channel width must be positive")
    size = 4**width if quantum else 2**width
    matrix = decode_array(row["matrix"], byte_limit=CHANNEL_BYTES)
    dtype = "<c16" if quantum else "<f8"
    if matrix.shape != (size, size) or matrix.dtype.str != dtype or not np.isfinite(matrix).all():
        raise WireError("Invalid projected noise matrix")
    if not quantum and (
        np.any(matrix < 0)
        or np.any(matrix > 1)
        or not np.allclose(matrix.sum(axis=1), 1, atol=1e-10, rtol=0)
    ):
        raise WireError("Readout probabilities must be stochastic")
    return matrix


def delay_profile(value):
    from qiskit.circuit import Delay
    from qiskit_aer.noise import LocalNoisePass, RelaxationNoisePass

    if (
        type(value) is not RelaxationNoisePass
        or value._ops != (Delay,)
        or value._method != "append"
        or getattr(value.run, "__func__", None) is not LocalNoisePass.run
        or value._func != value._thermal_relaxation_error
        or getattr(value._func, "__func__", None)
        is not RelaxationNoisePass._thermal_relaxation_error
        or value.requires
    ):
        raise WireError("Unsupported custom Aer noise pass")
    if any(len(x) > MAX_QUBITS for x in (value._t1s, value._t2s, value._p1s)):
        raise WireLimitError("Delay relaxation vector exceeds projection bounds")
    return {
        "dt": None if value._dt is None else float(value._dt),
        "t1": [None if x == math.inf else float(x) for x in value._t1s],
        "t2": [None if x == math.inf else float(x) for x in value._t2s],
        "population": [float(x) for x in value._p1s],
    }


def validate_delay(value):
    fields(value, {"dt", "t1", "t2", "population"})
    if value["dt"] is not None and number(value["dt"]) <= 0:
        raise WireError("Delay sampling time must be positive")
    t1 = bounded(value["t1"], MAX_QUBITS)
    t2 = bounded(value["t2"], MAX_QUBITS)
    population = bounded(value["population"], MAX_QUBITS)
    if not t1 or len(t1) != len(t2) or len(t1) != len(population):
        raise WireError("Inconsistent delay relaxation vectors")
    for first, second, excited in zip(t1, t2, population, strict=True):
        a = math.inf if first is None else number(first)
        b = math.inf if second is None else number(second)
        if a <= 0 or b <= 0 or b > 2 * a or not 0 <= number(excited) <= 1:
            raise WireError("Invalid delay relaxation parameters")


class NoiseModelCodec(BackendProjectionCodec):
    kind = "noise_model_projection"

    def matches_native(self, value):
        # Aer is an optional dependency. Its classes are loaded when used by the worker.
        module = sys.modules.get("qiskit_aer.noise.noise_model")
        return module is not None and type(value) is getattr(module, "NoiseModel", None)

    def capture(self, value):
        import numpy as np
        from qiskit_aer.noise import QuantumError, ReadoutError

        def channels(default, local, *, quantum):
            if len(default) + sum(len(qubits) for qubits in local.values()) > MAX_ROWS:
                raise WireLimitError("Noise model exceeds projection bounds")
            by_scope = [(gate, None, error) for gate, error in default.items()]
            by_scope += [
                (gate, list(qargs), error)
                for gate, qubits in local.items()
                for qargs, error in qubits.items()
            ]
            rows = []
            for gate, qargs, error in sorted(by_scope, key=lambda row: (row[0], row[1] or [])):
                if type(error) is not (QuantumError if quantum else ReadoutError):
                    raise WireError("Unsupported Aer channel type")
                width = integer(error.num_qubits, 2)
                matrix = aer_error_superop(error, width) if quantum else error.probabilities
                dtype = "<c16" if quantum else "<f8"
                rows.append(
                    {
                        "name": gate,
                        "qargs": qargs,
                        "width": width,
                        "matrix": array_record(
                            np.asarray(matrix, dtype=dtype), byte_limit=CHANNEL_BYTES
                        ),
                    }
                )
            return rows

        passes = value._custom_noise_passes
        if len(passes) > 1:
            raise WireError("Only one supported delay relaxation pass can be projected")
        return {
            "basis": sorted(value.basis_gates),
            "instructions": sorted(value.noise_instructions),
            "noisy_qubits": sorted(value.noise_qubits),
            "quantum": channels(
                value._default_quantum_errors, value._local_quantum_errors, quantum=True
            ),
            "readout": channels(
                {"measure": value._default_readout_error} if value._default_readout_error else {},
                {"measure": value._local_readout_errors},
                quantum=False,
            ),
            "delay": delay_profile(passes[0]) if passes else None,
        }

    def validate(self, state, index):
        fields(state, {"basis", "instructions", "noisy_qubits", "quantum", "readout", "delay"})
        names(state["basis"])
        names(state["instructions"])
        nodes = positions(state["noisy_qubits"])
        if list(nodes) != sorted(nodes):
            raise WireError("Noisy physical qubits must be sorted")
        for family in ("quantum", "readout"):
            keys = []
            for row in bounded(state[family]):
                fields(row, {"name", "qargs", "width", "matrix"})
                name = name_value(row["name"])
                if family == "readout" and name != "measure":
                    raise WireError("Readout noise requires measure")
                channel_matrix(row, quantum=family == "quantum")
                qargs = () if row["qargs"] is None else positions(row["qargs"], width=row["width"])
                keys.append((name, qargs))
            if keys != sorted(set(keys)):
                raise WireError("Invalid or duplicate noise scope")
        if state["delay"] is not None:
            validate_delay(state["delay"])

    def inline_matrix_bytes(self, state):
        quantum = sum(16 * 16 ** row["width"] for row in state["quantum"])
        readout = sum(8 * 4 ** row["width"] for row in state["readout"])
        return quantum + readout

    def array_bytes(self, state):
        return self.inline_matrix_bytes(state)


BACKEND_CODECS = {
    codec.kind: codec for codec in (CouplingMapCodec(), TargetCodec(), NoiseModelCodec())
}
