"""Trusted circuit synthesis checks. Candidate circuits cross the typed graph boundary."""

import math
from importlib.metadata import version
from numbers import Real

import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit import Barrier, Gate, Instruction, Measure, ParameterVector, Reset
from qiskit.circuit.library import GlobalPhaseGate, Initialize, LinearFunction
from qiskit.exceptions import QiskitError
from qiskit.quantum_info import Operator, Statevector

from graybench.graph_control_flow import native_operation

TOLERANCE = 1e-10
SYNTHESIS_TASK = None


def close(actual, expected):
    return np.allclose(actual, expected, atol=TOLERANCE, rtol=0)


def equivalent(actual, expected):
    overlap = np.vdot(expected, actual)
    return abs(overlap) > 0 and close(actual, expected * (overlap / abs(overlap)))


def finite_phase(raw):
    phase = float(raw)
    assert math.isfinite(phase), "Nonfinite circuit phase"
    return phase


def circuit_action(circuit, width, *, preparation=False, split_barriers=False):
    """Evaluate bounded, typed circuit data without invoking candidate methods."""
    assert isinstance(circuit, QuantumCircuit) and circuit.num_qubits == width, (
        "Incorrect circuit width or result type"
    )
    bits = circuit.num_clbits
    assert bits == 0 or (preparation and bits == width), "Incorrect classical width"
    action = Statevector.from_int(0, 1 << width) if preparation else Operator(np.eye(1 << width))
    segments, barriers, measured = [], [], set()
    remaining = 512

    def walk(body, wires, classical, depth, *, initialization=False):
        nonlocal action, remaining
        assert isinstance(body, QuantumCircuit) and depth <= 12, "Invalid circuit definition"
        data = body._data
        assert data.num_qubits == len(wires) and data.num_clbits == len(classical), (
            "Incorrect definition width"
        )
        assert not QuantumCircuit._from_circuit_data(data).num_parameters, "Unbound parameters"
        remaining -= len(data)
        assert remaining >= 0, "Circuit expansion exceeds 512 instructions"
        intrinsic = data.copy_empty_like()
        qmap = dict(zip(intrinsic.qubits, wires, strict=True))
        cmap = dict(zip(intrinsic.clbits, classical, strict=True))
        pending_reset = set(wires) if initialization else set()
        action = action * np.exp(1j * finite_phase(data.global_phase))
        for item in data:
            operation = native_operation(item, intrinsic)
            qargs = tuple(qmap[bit] for bit in item.qubits)
            cargs = tuple(cmap[bit] for bit in item.clbits)
            if pending_reset:
                assert (
                    operation.base_class is Reset and len(qargs) == 1 and qargs[0] in pending_reset
                ), "Initialize must reset all wires before preparation"
                pending_reset.remove(qargs[0])
                if not pending_reset:
                    action = Statevector.from_int(0, 1 << width)
                continue
            if operation.base_class is Barrier:
                if split_barriers and depth == 0:
                    barriers.append(tuple(sorted(qargs)))
                    segments.append(action.data)
                    action = Operator(np.eye(1 << width))
                continue
            if operation.base_class is Measure:
                assert (
                    preparation
                    and depth == 0
                    and len(qargs) == len(cargs) == 1
                    and qargs == cargs
                    and qargs[0] not in measured
                ), "Incorrect terminal readout mapping"
                measured.add(qargs[0])
                continue
            assert not measured and not cargs, "Unitary action must precede terminal readout"
            assert len(qargs) == operation.num_qubits, "Incorrect gate operands"
            if operation.base_class is GlobalPhaseGate:
                action = action * np.exp(1j * finite_phase(item.params[0]))
                continue
            if type(operation) is Initialize:
                assert preparation and depth == 0 and len(qargs) == width, (
                    "Only whole-register initialization is supported"
                )
                walk(operation.definition, qargs, (), depth + 1, initialization=True)
                initializer = QuantumCircuit(width)
                initializer.append(operation, qargs)
                try:
                    native = Statevector(initializer)
                except (QiskitError, TypeError, ValueError, ArithmeticError) as exc:
                    raise AssertionError("Invalid Initialize basis probability data") from exc
                assert equivalent(action.data, native.data), (
                    "Initialize basis probability or amplitude disagrees with its definition"
                )
                continue
            assert isinstance(operation, Gate) or type(operation) is Instruction, (
                "Expected a supported unitary instruction"
            )
            # Qiskit uses an intrinsic gate matrix in preference to its cached definition.
            matrix = item.matrix
            if matrix is None:
                walk(operation.definition, qargs, (), depth + 1)
                continue
            size = 1 << len(qargs)
            assert matrix.shape == (size, size) and np.isfinite(matrix).all(), (
                "Invalid numeric gate matrix"
            )
            assert close(matrix.conj().T @ matrix, np.eye(size)), "Invalid unitary matrix"
            local = Operator(matrix)
            if preparation:
                action = action.evolve(local, qargs=qargs)
            else:
                action = action.compose(local, qargs=qargs)
        assert not pending_reset, "Incomplete Initialize reset"

    walk(circuit, range(width), range(bits), 0)
    assert not measured or measured == set(range(width)), "Incomplete terminal readout"
    if split_barriers:
        return barriers, (*segments, action.data)
    return action.data


def su2(candidate):
    circuit = candidate()
    assert (
        isinstance(circuit, QuantumCircuit)
        and circuit.num_qubits == 3
        and not circuit.num_clbits
        and circuit.num_parameters == 12
    ), "Expected a 3-qubit circuit with 12 independent parameters"
    angles = ParameterVector("expected", 12)
    first, middle, last = (QuantumCircuit(3) for _ in range(3))
    for start, layer in ((0, first), (6, last)):
        for wire in range(3):
            layer.ry(angles[start + wire], wire)
            layer.rz(angles[start + 3 + wire], wire)
    middle.cx(1, 2)
    middle.cx(0, 1)
    vectors = [np.zeros(12), *np.eye(12) * 0.731]
    vectors.extend(np.random.default_rng(9119).uniform(-math.pi, math.pi, (5, 12)))
    entangle = Operator(middle).data
    for values in vectors:
        bound = circuit.assign_parameters(list(values))
        barriers, segments = circuit_action(bound, 3, split_barriers=True)
        assert barriers == [(0, 1, 2), (0, 1, 2)], "Expected two barriers spanning all three wires"
        expected = (
            Operator(first.assign_parameters(list(values[:6]))).data,
            entangle,
            Operator(last.assign_parameters(list(values[6:]))).data,
        )
        assert all(equivalent(a, b) for a, b in zip(segments, expected, strict=True)), (
            "Incorrect SU2 layer action"
        )


def distribution(candidate):
    for row in (
        {0: 1.0},
        {0: 0.1, 1: 0.1, 2: 0.7, 3: 0.1},
        {0: 0.5, 3: 0.5},
        {1: 0.5, 2: 0.5},
        {0: 0.3, 7: 0.7},
        {15: 0.37, 1: 0.15, 5: 0.0, 2: 0.48},
        {4: 1.0, 15: 0.0},
        {2: 0.49, 0: 0.51},
    ):
        width = max(1, max(row).bit_length())
        expected = [row.get(index, 0.0) for index in range(1 << width)]
        # The in/out graph may propagate mutations to arguments. Keep expected data independent.
        actual = circuit_action(candidate(dict(row)), width, preparation=True)
        assert close(np.abs(actual) ** 2, expected), "Incorrect basis probability distribution"


def chain(width):
    matrix = np.tril(np.ones((width, width), dtype=bool))
    circuit = QuantumCircuit(width)
    for wire in range(1, width):
        circuit.cx(wire - 1, wire)
    return matrix, Operator(circuit).data


def linear_blocks(circuit, expected):
    data = circuit._data
    intrinsic = data.copy_empty_like()
    qubits = {bit: index for index, bit in enumerate(intrinsic.qubits)}
    blocks = []
    for item in data:
        operation = native_operation(item, intrinsic)
        if type(operation) is LinearFunction:
            blocks.append((tuple(qubits[bit] for bit in item.qubits), operation))
    assert tuple(wires for wires, _ in blocks) == expected, "Incorrect linear block wire groups"
    for wires, operation in blocks:
        width = len(wires)
        matrix, action = chain(width)
        assert np.array_equal(operation.linear, matrix), "Incorrect linear block mapping"
        isolated = QuantumCircuit(width)
        isolated.append(operation, range(width))
        assert equivalent(circuit_action(isolated, width), action), "Incorrect linear block action"


def collect_linear(candidate):
    result = candidate()
    assert type(result) in (tuple, list) and len(result) == 2, "Expected two collected circuits"
    source = QuantumCircuit(5)
    source.h(0)
    for wire in range(4):
        source.cx(wire, wire + 1)
    full, limited = result
    for circuit, blocks in (
        (full, ((0, 1, 2, 3, 4),)),
        (limited, ((0, 1, 2), (2, 3, 4))),
    ):
        assert isinstance(circuit, QuantumCircuit) and circuit.num_qubits == 5
        linear_blocks(circuit, blocks)
        assert equivalent(circuit_action(circuit, 5), Operator(source).data), (
            "Incorrect collected circuit action"
        )


PAULI = {
    "I": np.eye(2),
    "X": np.array([[0, 1], [1, 0]]),
    "Y": np.array([[0, -1j], [1j, 0]]),
    "Z": np.diag([1, -1]),
}


def ordered_evolution(candidate):
    for labels, times, reps in (
        (("X", "Y", "Z"), (1.0, 2.0, 3.0), 1),
        (("Y", "X"), (-0.43, 0.81), 3),
        (("IX", "YZ", "II"), (0.52, -0.75, 0.38), 2),
        (("I", "Z", "Y"), (0.54, 0.0, -0.36), 1),
        (("XYZ", "IZY", "IIX", "XYZ"), (0.9, 0.26, 0.0, -0.9), 4),
        (("ZIYX", "XXZI"), (0.13, -0.6), 2),
        (("ZXI",), (-0.73,), 3),
    ):
        width = len(labels[0])
        eye = np.eye(1 << width, dtype=complex)
        expected = eye
        for label, time in zip(labels, times, strict=True):
            term = np.ones((1, 1))
            for letter in label:
                term = np.kron(term, PAULI[letter])
            expected = (math.cos(time) * eye - 1j * math.sin(time) * term) @ expected
        actual = circuit_action(candidate(list(labels), list(times), reps), width)
        assert close(actual, expected), "Incorrect ordered Pauli evolution action or phase"


def ripple_adder(candidate):
    for n in (3, 1, 2):
        mask = (1 << n) - 1
        for kind in ("full", "fixed", "half"):
            full = kind == "full"
            fixed = kind == "fixed"
            width = 2 * n + (1 if fixed else 2)
            # For half and fixed adders the most significant qubit is a clean helper.
            columns = np.arange(1 << (width if full else width - 1))
            first = columns >> full & mask
            shift = n + full
            second = columns >> shift & mask
            total = first + second + (columns & 1 if full else 0)
            rows = columns ^ (second << shift) ^ ((total & mask) << shift)
            if not fixed:
                rows ^= (total >> n) << (2 * n + full)
            expected = np.zeros((1 << width, len(columns)))
            expected[rows, columns] = 1
            actual = circuit_action(candidate(n, kind), width)
            assert equivalent(actual[:, columns], expected), "Incorrect coherent adder action"


def process_fidelity(candidate):
    hadamard = np.array([[1, 1], [1, -1]]) / math.sqrt(2)
    for phase, relative in (
        (0.5, 0.0),
        (1.2, 0.9),
        (-2.7, 0.9),
        (0.0, math.pi),
        (-0.9, -1.42),
        (5.4, 2.27),
        (-math.pi, -2 * math.pi),
    ):
        other = np.exp(1j * phase) * np.diag([1, np.exp(1j * relative)]) @ hadamard
        expected = abs(np.trace(hadamard.conj().T @ other)) ** 2 / 4
        actual = candidate(phase, relative)
        assert (
            isinstance(actual, Real)
            and not isinstance(actual, (bool, np.bool_))
            and math.isfinite(actual)
            and close(actual, expected)
        ), "Incorrect process fidelity"


CHECKS = {
    9: su2,
    77: distribution,
    86: collect_linear,
    112: ordered_evolution,
    119: ripple_adder,
    126: process_fidelity,
}


def check(candidate):
    if version("qiskit") != "2.4.2":
        raise RuntimeError("Expected the pinned Qiskit runtime")
    assert callable(candidate), "Expected a callable benchmark entry point"
    CHECKS[SYNTHESIS_TASK](candidate)
