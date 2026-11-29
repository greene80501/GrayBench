"""Trusted Qiskit checks for instruction rewriting, approximation, and graph states."""

from collections import defaultdict
from importlib.metadata import version
from math import isfinite, pi
from random import Random

import numpy as np
from qiskit import QuantumCircuit, QuantumRegister
from qiskit.circuit import Barrier, CircuitInstruction, Measure, ParameterExpression
from qiskit.circuit.library import efficient_su2, get_standard_gate_name_mapping
from qiskit.dagcircuit import DAGOpNode
from qiskit.quantum_info import Clifford, Operator
from qiskit_ibm_runtime.fake_provider import FakeKyoto

from graybench.graph_packed import standards

REWRITE_GATES = frozenset(
    {
        "h",
        "x",
        "y",
        "z",
        "s",
        "t",
        "rx",
        "ry",
        "rz",
        "cx",
        "cz",
        "ccz",
        "swap",
        "barrier",
        "measure",
    }
)
APPROXIMATE_INPUT = frozenset({"h", "t", "tdg", "rx", "ry", "rz", "p", "u", "cx", "cz"})
APPROXIMATE_OUTPUT = frozenset({"h", "t", "tdg", "cx", "cz"})
GRAPH_GATES = frozenset(
    {
        "id",
        "h",
        "x",
        "y",
        "z",
        "s",
        "sdg",
        "sx",
        "sxdg",
        "rx",
        "ry",
        "rz",
        "cx",
        "cy",
        "cz",
        "swap",
    }
)
TRANSFORM_TASK = None


def real(value):
    val = value.numeric() if isinstance(value, ParameterExpression) else value
    assert type(val) in (int, float) and isfinite(val), "Expected a finite numeric gate parameter"
    return val


def recorded(circuit, width, classical, gate_names, maximum):
    assert type(circuit) is QuantumCircuit, "Expected a plain QuantumCircuit"
    packed = circuit._data
    assert packed.num_qubits == width and packed.num_clbits == classical, (
        "Incorrect circuit bit count"
    )
    assert len(packed) <= maximum and not packed.parameters, (
        "Circuit instruction count or parameter bound exceeded"
    )
    intrinsic = packed.copy_empty_like()
    assert circuit.qubits == intrinsic.qubits and circuit.clbits == intrinsic.clbits, (
        "Circuit bit order differs from native operands"
    )
    qubits = {bit: i for i, bit in enumerate(intrinsic.qubits)}
    clbits = {bit: i for i, bit in enumerate(intrinsic.clbits)}
    standard_gates = standards()
    templates = get_standard_gate_name_mapping()
    operations = []
    for item in packed:
        name = item.name
        assert name in gate_names, "Invalid instruction name for this circuit profile"
        qargs = tuple(qubits[q] for q in item.qubits)
        cargs = tuple(clbits[c] for c in item.clbits)
        assert len(qargs) == len(set(qargs)), "Duplicate native qubit operand"
        params = tuple(real(param) for param in item.params)
        wrapper = item.operation
        native = DAGOpNode.from_instruction(item)
        assert native.num_qubits == wrapper.num_qubits == len(
            qargs
        ) and native.num_clbits == wrapper.num_clbits == len(cargs), (
            "Native instruction arity does not match its operands"
        )
        assert wrapper.name == name and tuple(real(p) for p in wrapper.params) == params, (
            "Native instruction and Python wrapper disagree"
        )
        if name == "barrier":
            assert wrapper.base_class is Barrier and qargs and not cargs and not params, (
                "Invalid native barrier"
            )
            qargs = tuple(sorted(qargs))
        elif name == "measure":
            assert wrapper.base_class is Measure and len(qargs) == len(cargs) == 1 and not params, (
                "Invalid native measure"
            )
        else:
            _, arity, count = standard_gates[name]
            assert (
                item.is_standard_gate()
                and wrapper.base_class is templates[name].base_class
                and arity == len(qargs)
                and not cargs
                and len(params) == count
            ), "Invalid native standard gate"
        operations.append((name, qargs, cargs, params))
    return real(packed.global_phase), operations


def unitary_circuit(width, operations, phase=0.0):
    qc = QuantumCircuit(width, global_phase=phase)
    kinds = standards()
    for name, qargs, _, params in operations:
        native = CircuitInstruction.from_standard(
            kinds[name][0], [qc.qubits[i] for i in qargs], params
        )
        qc._data.append(native)
    return qc


def circuit_streams(records):
    streams = defaultdict(list)
    for row in records:
        _, qargs, cargs, _ = row
        for wire in qargs:
            streams["q", wire].append(row)
        for wire in cargs:
            streams["c", wire].append(row)
    return dict(streams)


def rewrite_input(case):
    if case == 0:
        qc = QuantumCircuit(1)
        qc.x(0)
        qc.z(0)
    elif case == 1:
        qc = QuantumCircuit(3)
        qc.h(1)
        qc.z(1)
        qc.cz(0, 1)
        qc.cx(1, 2)
    elif case == 2:
        a, b = QuantumRegister(2, "a"), QuantumRegister(3, "b")
        qc = QuantumCircuit(b, a, global_phase=0.317)
        qc.z(a[1])
        qc.rx(-0.73, b[1])
        qc.ccz(a[0], b[1], b[2])
        qc.z(b[1])
        qc.cz(a[1], b[0])
        qc.swap(b[2], a[1])
        qc.z(b[0])
        qc.z(b[0])
    elif case == 3:
        qc = QuantumCircuit(4, 3)
        qc.h(1)
        qc.z(2)
        qc.cx(1, 3)
        qc.barrier(2, 0, 1)
        qc.z(1)
        qc.measure([2, 1, 3], [0, 2, 0])
    elif case == 4:
        qc = QuantumCircuit(4, global_phase=0.48)
        qc.y(0)
        qc.s(2)
        qc.t(1)
        qc.rz(-0.61, 0)
        qc.ry(0.18, 3)
        qc.ccz(3, 0, 1)
    else:
        qc = QuantumCircuit(2)
    return qc


def check_rewrite(candidate):
    for case in range(6):
        source = rewrite_input(case)
        phase, before = recorded(source, source.num_qubits, source.num_clbits, REWRITE_GATES, 16)
        correct = []
        for row in before:
            name, qargs, cargs, params = row
            if name == "z":
                correct.extend((gate, qargs, cargs, params) for gate in ("h", "x", "h"))
            else:
                correct.append(row)
        result = candidate(source)
        # The candidate may edit the argument in place, so use independent source dimensions.
        expected = rewrite_input(case)
        actual_phase, after = recorded(
            result, expected.num_qubits, expected.num_clbits, REWRITE_GATES, 48
        )
        assert abs(np.exp(1j * phase) - np.exp(1j * actual_phase)) <= 1e-10, (
            "Rewrite changed global phase"
        )
        assert circuit_streams(after) == circuit_streams(correct), "Incorrect wire rewrite"


def approximation_input(case):
    if case == 4:
        return QuantumCircuit(2, global_phase=0.19)
    if case == 5:
        template = efficient_su2(2, reps=1, entanglement="linear")
        return template.assign_parameters((0.62, -0.22, 1.48, 0.79, -0.38, 1.27, 0.44, -1.32))
    if case == 6:
        qc = QuantumCircuit(2)
        qc.p(-0.87, 1)
        qc.u(1.22, -0.75, 0.28, 0)
        qc.cz(0, 1)
        qc.tdg(0)
        qc.rx(0.35, 1)
        return qc
    if case == 7:
        rng = Random(42)
        qc = QuantumCircuit(3)
        for i in range(12):
            qc.u(*(rng.uniform(-pi, pi) for _ in range(3)), i % 3)
        return qc
    width, angles = (
        (1, (0.17, -0.91, 0.39)),
        (1, (2.21, -1.37, 1.84)),
        (2, (0.83, -1.79, 2.91)),
        (3, (1.67, -0.447, 2.061)),
    )[case]
    qc = QuantumCircuit(width, global_phase=0.23)
    qc.rx(angles[0], 0)
    qc.rz(angles[1], width - 1)
    if width > 1:
        qc.cx(0, width - 1)
    qc.ry(angles[2], width - 1)
    if width > 2:
        qc.cz(1, 0)
        qc.rx(-0.73, 1)
        qc.rz(0.37, 2)
        qc.cx(2, 1)
        qc.ry(-0.47, 0)
    return qc


def spectral_error(expected, actual):
    relative_phase = np.vdot(expected, actual)
    if not np.isfinite(relative_phase) or abs(relative_phase) < 1e-12:
        return float("inf")
    aligned = expected * (relative_phase / abs(relative_phase))
    return float(np.linalg.norm(actual - aligned, ord=2))


def wire_segments(width, operations):
    boundaries = [[] for _ in range(width)]
    segments = [[np.eye(2, dtype=complex)] for _ in range(width)]
    cache = {}
    for row in operations:
        name, qargs, _, params = row
        if len(qargs) == 1:
            key = name, params
            if key not in cache:
                cache[key] = Operator(unitary_circuit(1, [(name, (0,), (), params)])).data
            wire = qargs[0]
            segments[wire][-1] = cache[key] @ segments[wire][-1]
        else:
            for wire in qargs:
                boundaries[wire].append(row)
                segments[wire].append(np.eye(2, dtype=complex))
    return boundaries, segments


def check_approximation(candidate):
    for case in range(8):
        source = approximation_input(case)
        width = source.num_qubits
        _, before = recorded(source, width, 0, APPROXIMATE_INPUT, 12)
        reference = Operator(unitary_circuit(width, before)).data
        result = candidate(source)
        _, after = recorded(result, width, 0, APPROXIMATE_OUTPUT | APPROXIMATE_INPUT, 4096)
        assert all(name in APPROXIMATE_OUTPUT for name, _, _, _ in after), (
            "Single-qubit approximation must use only H, T or Tdg"
        )
        original_boundaries, original_segments = wire_segments(width, before)
        actual_boundaries, actual_segments = wire_segments(width, after)
        assert actual_boundaries == original_boundaries, "Changed two-qubit gates or wire order"
        for old, new in zip(original_segments, actual_segments, strict=True):
            assert all(spectral_error(a, b) <= 0.10 for a, b in zip(old, new, strict=True)), (
                "Single-qubit approximation exceeds the error bound"
            )
        actual = Operator(unitary_circuit(width, after)).data
        assert spectral_error(reference, actual) <= 0.10, (
            "Full approximation exceeds the error bound"
        )


def check_graph_state(candidate):
    backend = FakeKyoto()
    width = backend.num_qubits
    edges = {tuple(sorted(pair)) for pair in backend.coupling_map.get_edges()}
    _, operations = recorded(candidate(), width, 0, GRAPH_GATES, 1024)
    # Undo the desired graph preparation. The result must stabilize |0...0>
    # with the positive signs. This compares the state, including every phase.
    canonical = []
    for name, qargs, cargs, params in operations:
        angles = []
        for angle in params:
            phase = np.exp(1j * angle)
            canonical_angle = round(np.angle(phase) / (pi / 2)) * (pi / 2)
            assert abs(phase - np.exp(1j * canonical_angle)) <= 1e-10, (
                "Expected a Clifford rotation"
            )
            angles.append(canonical_angle)
        canonical.append((name, qargs, cargs, tuple(angles)))
    circuit = unitary_circuit(width, canonical)
    for a, b in sorted(edges):
        circuit.cz(a, b)
    circuit.h(range(width))
    tableau = Clifford(circuit)
    assert not tableau.stab_x.any() and not tableau.stab_phase.any(), (
        "Incorrect graph state for Kyoto physical qubit order"
    )


def check(candidate):
    if version("qiskit") != "2.4.2" or version("qiskit-ibm-runtime") != "0.45.0":
        raise RuntimeError("Expected the pinned circuit transformation environment")
    assert callable(candidate), "Expected a benchmark entry point"
    {76: check_rewrite, 100: check_approximation, 101: check_graph_state}[TRANSFORM_TASK](candidate)
