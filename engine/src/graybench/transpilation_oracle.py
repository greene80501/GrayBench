"""Trusted output checks for compiled circuits, physical schedules and SWAP routing."""

from importlib.metadata import version
from math import isfinite, pi, sin
from numbers import Integral, Real

import numpy as np
from qiskit import QuantumCircuit, QuantumRegister
from qiskit.circuit import Barrier, Delay, Gate, Measure, ParameterExpression
from qiskit.circuit.library import CXGate, HGate, RYGate, SwapGate, efficient_su2
from qiskit.exceptions import QiskitError
from qiskit.quantum_info import Clifford, Operator, SparsePauliOp
from qiskit.synthesis.qft import synth_qft_full
from qiskit.transpiler import Layout, TranspileLayout
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime.fake_provider import (
    FakeAuckland,
    FakeBrisbane,
    FakeCairoV2,
    FakeKyiv,
    FakeKyoto,
    FakeOsaka,
    FakeOslo,
    FakeSherbrooke,
    FakeSydneyV2,
    FakeTorontoV2,
)

from graybench.graph_control_flow import native_operation


def ghz(width):
    qc = QuantumCircuit(width)
    qc.h(0)
    qc.cx(0, range(1, width))
    return qc


def circuit_parts(circuit, width, classical, *, max_operations=512):
    assert type(circuit) is QuantumCircuit, "Expected a QuantumCircuit"
    packed = circuit._data
    assert packed.num_qubits == width and packed.num_clbits == classical, (
        "Incorrect physical circuit width or classical bit count"
    )
    assert (
        len(packed) <= max_operations and not packed.parameters and numeric(packed.global_phase)
    ), "Invalid compiled circuit size, parameters or global phase"
    intrinsic = packed.copy_empty_like()
    assert circuit.qubits == intrinsic.qubits and circuit.clbits == intrinsic.clbits, (
        "Circuit public bit order differs from its native instructions"
    )
    qubits = {bit: i for i, bit in enumerate(intrinsic.qubits)}
    clbits = {bit: i for i, bit in enumerate(intrinsic.clbits)}
    parts = []
    for item in packed:
        wrapper = item.operation
        assert item.is_standard_gate() or wrapper.base_class in (Barrier, Delay, Measure), (
            "Expected a native standard gate, barrier, delay or measure"
        )
        op = native_operation(item, intrinsic)
        assert (
            op.base_class is wrapper.base_class
            and op.name == item.name == wrapper.name
            and op.num_qubits == wrapper.num_qubits == len(item.qubits)
            and op.num_clbits == wrapper.num_clbits == len(item.clbits)
            and (op.base_class is not Delay or op.unit == wrapper.unit)
            and tuple(op.params) == tuple(item.params) == tuple(wrapper.params)
        ), "Native instruction and Python wrapper disagree"
        parts.append(
            (
                op,
                tuple(qubits[q] for q in item.qubits),
                tuple(clbits[c] for c in item.clbits),
            )
        )
    return parts


def numeric_value(param):
    return param.numeric() if isinstance(param, ParameterExpression) else param


def numeric(param):
    value = numeric_value(param)
    return type(value) in (int, float) and isfinite(value)


def layout_bits(layout, width):
    assert type(layout) is Layout, "Expected a Qiskit Layout"
    mapping = layout.get_virtual_bits()
    assert (
        len(mapping) == width
        and all(type(index) is int for index in mapping.values())
        and set(mapping.values()) == set(range(width))
        and layout.get_physical_bits() == {index: bit for bit, index in mapping.items()}
    ), "Layout maps are not inverse permutations"
    return set(mapping)


def physical_layout(circuit, source, width, *, supplied):
    logical_width = source.num_qubits
    layout = circuit.layout
    assert type(layout) is TranspileLayout and layout._input_qubit_count == logical_width, (
        "Missing or incorrect transpiler layout"
    )
    native_qubits = circuit._data.copy_empty_like().qubits
    assert layout._output_qubit_list == native_qubits, "Layout uses incorrect output qubits"
    initial_bits = layout_bits(layout.initial_layout, width)
    inputs = layout.input_qubit_mapping
    assert (
        set(inputs) == initial_bits
        and all(type(index) is int for index in inputs.values())
        and set(inputs.values()) == set(range(width))
    ), "Invalid layout input mapping"
    if supplied:
        assert all(inputs.get(bit) == i for i, bit in enumerate(source.qubits)), (
            "Layout does not identify the supplied logical input qubits"
        )
    if layout.final_layout is not None:
        assert layout_bits(layout.final_layout, width) == set(native_qubits), (
            "Routing layout does not use the physical output qubits"
        )
    try:
        initial = layout.initial_index_layout()
        final = layout.final_index_layout(filter_ancillas=False)
        logical_final = layout.final_index_layout()
    except (IndexError, KeyError, TypeError, ValueError, QiskitError) as error:
        raise AssertionError("Invalid layout permutations") from error
    for placement in initial, final:
        assert len(placement) == width and all(type(i) is int for i in placement), (
            "Invalid layout permutations"
        )
        assert set(placement) == set(range(width)), "Invalid layout permutations"
    assert final[:logical_width] == logical_final, "Invalid logical final placement"
    return initial, final


def target_instruction(target, operation, wires):
    assert target.instruction_supported(operation_name=operation.name, qargs=wires), (
        f"Unsupported target instruction {operation.name} on {wires}"
    )
    native = target.operation_from_name(operation.name)
    assert (
        operation.base_class is native.base_class
        and len(operation.params) == len(native.params)
        and all(numeric(param) for param in operation.params)
    ), f"Invalid target instruction {operation.name}"


def append_swaps(circuit, initial, final, physical):
    locations = {wire: wire for wire in physical}
    for start, end in zip(initial, final, strict=True):
        if start not in locations:
            continue
        current = locations[start]
        if current == end:
            continue
        other = next(wire for wire, value in locations.items() if value == end)
        circuit.swap(physical[current], physical[end])
        locations[start], locations[other] = end, current


def check_action(source, gates, initial, final, *, dense):
    ideal_gates = [
        (item.operation, tuple(source.find_bit(q).index for q in item.qubits))
        for item in source.data
        if isinstance(item.operation, Gate)
    ]
    if dense:
        # A bounded dense operator for non-Clifford inputs. All removed wires are
        # untouched and fixed by the output permutation, so they factor as identity.
        active = set(initial[: source.num_qubits])
        active.update(wire for _, wires in gates for wire in wires)
        for a, b in zip(initial, final, strict=True):
            if a != b:
                active.update((a, b))
        assert len(active) <= 9, "Circuit exceeds nine active physical qubits"
    else:
        active = set(range(len(initial)))
        for operation, _ in gates:
            for param in operation.params:
                angle = param.numeric() if isinstance(param, ParameterExpression) else param
                turns = angle / (pi / 2)
                assert abs(turns - round(turns)) <= 1e-10, "Expected a Clifford rotation angle"
    physical = {wire: i for i, wire in enumerate(sorted(active))}
    expected, actual = QuantumCircuit(len(physical)), QuantumCircuit(len(physical))
    for op, wires in ideal_gates:
        expected.append(op, tuple(physical[initial[wire]] for wire in wires))
    append_swaps(expected, initial, final, physical)
    for op, wires in gates:
        actual.append(op, tuple(physical[wire] for wire in wires))
    try:
        if dense:
            equivalent = Operator(actual).equiv(Operator(expected), atol=1e-9, rtol=0)
        else:
            equivalent = Clifford(actual) == Clifford(expected)
    except (QiskitError, ValueError, TypeError, OverflowError) as error:
        raise AssertionError("Could not verify the logical circuit action") from error
    assert equivalent, "Incorrect logical circuit action after layout permutations"


def check_readout_and_gates(parts, target, source, final, *, scheduled, barrier_required):
    ideal_measurements = {
        (final[source.find_bit(item.qubits[0]).index], source.find_bit(item.clbits[0]).index)
        for item in source.data
        if isinstance(item.operation, Measure)
    }
    gates, measured, destinations, barriers = [], set(), set(), []
    protected_wires = set(final[: source.num_qubits])
    for operation, wires, clbits in parts:
        assert len(set(wires)) == len(wires) and len(wires) == operation.num_qubits, (
            "Invalid physical gate operands"
        )
        if operation.base_class is Barrier:
            assert not clbits and wires, "Invalid terminal barrier"
            barriers.append((set(wires), not destinations))
            continue
        target_instruction(target, operation, wires)
        if operation.base_class is Measure:
            assert len(wires) == len(clbits) == 1 and wires[0] not in measured, (
                "Invalid terminal measurement"
            )
            measured.add(wires[0])
            destinations.add((wires[0], clbits[0]))
        elif scheduled and operation.base_class is Delay:
            assert len(wires) == 1 and not clbits, "Invalid delay instruction"
        else:
            assert isinstance(operation, Gate) and not clbits, "Unexpected physical instruction"
            assert not measured.intersection(wires), "Gate after terminal measurement"
            if barrier_required and barriers:
                assert not protected_wires.intersection(wires), "Gate after terminal barrier"
            gates.append((operation, wires))
    assert destinations == ideal_measurements, "Incorrect terminal measurement destinations"
    if barrier_required:
        assert barriers == [(protected_wires, True)], "Incorrect terminal barrier scope or position"
    return gates


def check_schedule(circuit, parts, target):
    starts = circuit._op_start_times
    horizon = circuit._duration
    if not parts:
        assert circuit._unit == "dt" and type(horizon) is int and horizon == 0, (
            "Incorrect empty schedule duration"
        )
        assert starts in (None, []), "Invalid empty schedule start times"
        return
    assert (
        type(starts) is list
        and len(starts) == len(parts)
        and all(type(t) is int and t >= 0 for t in starts)
        and circuit._unit == "dt"
        and type(horizon) is int
        and horizon >= 0
    ), "Missing or invalid dt schedule"
    durations = target.durations()
    gate_events = []
    earliest_ends = [0] * target.num_qubits
    occupied_until = [0] * target.num_qubits
    occupied_wires = set()
    for start, (operation, wires, _) in zip(starts, parts, strict=True):
        assert all(occupied_until[wire] == start for wire in wires), "Schedule has gaps or overlaps"
        if operation.base_class is Delay:
            assert operation.unit == "dt" and type(operation.duration) is int, "Invalid dt delay"
            length = operation.duration
            assert length > 0, "Nonpositive dt delay"
        else:
            length = durations.get(operation, wires, unit="dt")
            assert type(length) is int and length >= 0, "Invalid target tick duration"
            gate_events.append((start, length, wires))
            earliest = max(earliest_ends[wire] for wire in wires)
            for wire in wires:
                earliest_ends[wire] = earliest + length
        for wire in wires:
            occupied_until[wire] = start + length
            occupied_wires.add(wire)
    assert horizon == max(earliest_ends), "Incorrect schedule duration"
    assert all(occupied_until[wire] == horizon for wire in occupied_wires), (
        "Schedule delay padding does not reach the duration"
    )
    next_starts = [horizon] * target.num_qubits
    for observed, length, wires in reversed(gate_events):
        latest = min(next_starts[wire] for wire in wires) - length
        assert observed == latest, "Gate start is not ALAP"
        for wire in wires:
            next_starts[wire] = latest


def check_compiled(source, compiled, backend, number, *, supplied=False):
    width, logical_width = backend.num_qubits, source.num_qubits
    parts = circuit_parts(compiled, width, source.num_clbits)
    initial, final = physical_layout(compiled, source, width, supplied=supplied)
    if number == 18:
        assert initial[:logical_width] == list(range(logical_width)), "Expected trivial layout"
    elif number == 19:
        assert initial[:logical_width] != list(range(logical_width)), "Expected nontrivial layout"
        assert compiled.depth() < 150, "Toronto gate depth must be below 150"
    elif number == 21:
        connected = {frozenset(edge) for edge in backend.coupling_map.get_edges()}
        assert frozenset(initial[:2]) in connected, "Expected a connected initial pair on Oslo"
    gates = check_readout_and_gates(
        parts,
        backend.target,
        source,
        final,
        scheduled=number == 22,
        barrier_required=number in (18, 19),
    )
    check_action(source, gates, initial, final, dense=number == 16)
    if number == 22:
        check_schedule(compiled, parts, backend.target)


def cairo_input(case):
    if case == 0:
        qc = QuantumCircuit(4, 3)
        qc.cx([0, 1, 2, 3], [1, 2, 3, 0])
    elif case == 1:
        qc = QuantumCircuit(2, global_phase=0.21)
        qc.h(1)
        qc.cx(1, 0)
        qc.rz(0.37, 0)
    elif case == 2:
        qc = QuantumCircuit(3, 3)
        qc.ry(-0.44, 2)
        qc.cz(2, 0)
        qc.measure([2, 0], [1, 2])
    elif case == 3:
        qc = QuantumCircuit(5)
        qc.ry(0.63, 4)
        qc.cp(0.74, 4, 0)
        qc.cx(0, 2)
        qc.rz(-0.19, 1)
        qc.cx(4, 3)
    elif case == 4:
        qc = QuantumCircuit(2)
    else:
        qc = QuantumCircuit(4)
        qc.h(3)
        qc.swap(0, 1)
        qc.cx(3, 1)
        qc.rx(-0.33, 2)
    return qc


def auckland_input(case):
    if case == 0:
        return ghz(2)
    if case in (3, 4):
        qc = QuantumCircuit(2)
        if case == 4:
            qc.s(0)
        qc.x(1)
        qc.x(1)
        return qc
    qc = QuantumCircuit(4)
    qc.h(0)
    qc.cx(0, 1)
    if case == 1:
        qc.sx(3)
    else:
        qc.x(2)
        qc.cx(2, 3)
        qc.cx(0, 1)
    return qc


def check_routed(candidate):
    names = {HGate: "h", CXGate: "cx", SwapGate: "swap"}
    cases = (
        tuple((i, i + 1) for i in range(6)),
        tuple((i + 1, i) for i in range(6)),
        tuple((0, i) for i in range(1, 7)),
        ((5, 3), (5, 4), (5, 6), (3, 0), (3, 2), (2, 1)),
        ((6, 2), (2, 5), (5, 0), (0, 3), (3, 1), (1, 4), (4, 6), (0, 4)),
    )
    for edges in cases:
        output = candidate([list(edge) for edge in edges])
        linked = {frozenset(edge) for edge in edges}
        physical_to_logical = list(range(7))
        gates = []
        for operation, wires, clbits in circuit_parts(output, 7, 0):
            cls = operation.base_class
            assert names.get(cls) == operation.name and not clbits and not operation.params, (
                "Unexpected routing instruction"
            )
            assert len(wires) == operation.num_qubits, "Invalid routing instruction operands"
            if cls in (CXGate, SwapGate):
                assert frozenset(wires) in linked, "Missing physical coupling edge"
            if cls is SwapGate:
                a, b = wires
                physical_to_logical[a], physical_to_logical[b] = (
                    physical_to_logical[b],
                    physical_to_logical[a],
                )
            gates.append((operation, wires))
        assert len(gates) <= 128, "Too many routing operations"
        final = [physical_to_logical.index(logical) for logical in range(7)]
        check_action(ghz(7), gates, list(range(7)), final, dense=False)


def ranking_input(number, case):
    if case == 0:
        return ghz(2) if number == 102 else synth_qft_full(4)
    if case == 1:
        return QuantumCircuit(2)
    if case == 2:
        qc = QuantumCircuit(4)
        qc.ry(0.415, 3)
        qc.cz(3, 0)
        qc.cp(-0.931, 0, 2)
        qc.cx(1, 3)
        qc.rz(0.74, 3)
        qc.rx(0.23, 2)
        return qc
    if case == 4:
        qc = QuantumCircuit(4)
        qc.cz(3, 1)
        qc.cp(0.1666, 0, 3)
        qc.cx(0, 1)
        qc.cp(0.9831, 0, 3)
        qc.cp(0.5620, 2, 0)
        qc.swap(2, 3)
        qc.cz(0, 3)
        qc.cp(0.3454, 0, 3)
        qc.cx(3, 1)
        qc.cp(0.1562, 0, 1)
        qc.cp(0.9183, 1, 3)
        qc.cz(2, 1)
        return qc
    a, b = QuantumRegister(1, "a"), QuantumRegister(2, "b")
    qc = QuantumCircuit(b, a)
    qc.x(a[0])
    qc.h(b[0])
    qc.swap(b[1], a[0])
    qc.cx(a[0], b[0])
    qc.rz(-0.171, b[0])
    return qc


def circuit_metric(number, instructions):
    if number == 102:
        return len(instructions)
    return sum(
        5 if len(wires) == 2 else 1 if operation.name == "rz" else 2
        for operation, wires, _ in instructions
    )


def check_ranking(candidate, number):
    if number == 102:
        devices = (FakeKyiv, FakeKyoto, FakeAuckland)
        level = 0
    else:
        devices = (FakeOsaka, FakeSherbrooke, FakeBrisbane)
        level = 3
    backends = {backend.name: backend for backend in (device() for device in devices)}
    for case in range(5):
        source = ranking_input(number, case)
        result = candidate() if case == 0 else candidate(ranking_input(number, case))
        assert type(result) in (tuple, list) and len(result) == 2, (
            "Return a pair with the result and compiled circuits"
        )
        claim, circuits = result
        assert type(circuits) is dict and set(circuits) == set(backends), (
            "Return compiled circuits for the exact three backends"
        )
        metrics = {}
        for name, backend in backends.items():
            circuit = circuits[name]
            parts = circuit_parts(circuit, backend.num_qubits, 0, max_operations=4096)
            assert all(isinstance(operation, Gate) for operation, _, _ in parts), (
                "Backend rankings require unitary target gates"
            )
            initial, final = physical_layout(
                circuit, source, backend.num_qubits, supplied=case != 0
            )
            gates = check_readout_and_gates(
                parts, backend.target, source, final, scheduled=False, barrier_required=False
            )
            check_action(source, gates, initial, final, dense=True)
            preset = generate_preset_pass_manager(
                backend=backend, optimization_level=level, seed_transpiler=1234
            ).run(source)
            reference_parts = circuit_parts(preset, backend.num_qubits, 0, max_operations=4096)
            expected = circuit_metric(number, reference_parts)
            metrics[name] = circuit_metric(number, parts)
            assert metrics[name] == expected, f"{name} circuit differs from pinned preset metric"
        if number == 102:
            assert (
                type(claim) is str and claim in metrics and metrics[claim] == min(metrics.values())
            ), "Claim does not name a backend with the minimum instruction count"
        else:
            assert (
                isinstance(claim, Integral)
                and type(claim) is not bool
                and claim == max(metrics.values())
            ), "Claim is not the maximum weighted cost"


def pauli_residual(observed, expected):
    groups = {}
    for sign, operator in ((1, observed), (-1, expected)):
        paulis = operator.paulis
        for x, z, phase, coefficient in zip(
            paulis.x, paulis.z, paulis.phase, operator.coeffs, strict=True
        ):
            key = (x.tobytes(), z.tobytes())
            signed = sign * (-1j) ** (int(phase) % 4) * complex(coefficient)
            groups[key] = groups.get(key, 0j) + signed
    return sum(abs(value) for value in groups.values())


def check_estimator(candidate):
    from qiskit_ibm_runtime import EstimatorOptions, EstimatorV2

    if version("qiskit-aer") != "0.17.0":
        raise RuntimeError("Expected Qiskit Aer 0.17.0 for local estimation")
    backend = FakeAuckland()
    template = efficient_su2(5, reps=2, entanglement="pairwise")
    preset = generate_preset_pass_manager(
        backend=backend, optimization_level=1, seed_transpiler=789
    ).run(template)
    options = EstimatorOptions(default_precision=1 / 64, simulator={"seed_simulator": 2718})
    estimator = EstimatorV2(mode=backend, options=options)
    for seed in (1234, 4312, 29016):
        parameters = np.random.default_rng(seed).uniform(-pi, pi, template.num_parameters)
        source = template.assign_parameters(parameters)
        result = candidate() if seed == 1234 else candidate(parameters.tolist())
        assert type(result) in (tuple, list) and len(result) == 3, (
            "Return a triple with the bound circuit, mapped observable and expectation"
        )
        circuit, observable, claim = result
        parts = circuit_parts(circuit, backend.num_qubits, 0)
        assert all(isinstance(operation, Gate) for operation, _, _ in parts), (
            "Estimator circuit must contain only unitary target gates"
        )
        initial, final = physical_layout(circuit, source, backend.num_qubits, supplied=False)
        gates = check_readout_and_gates(
            parts, backend.target, source, final, scheduled=False, barrier_required=False
        )
        check_action(source, gates, initial, final, dense=True)
        reference = preset.assign_parameters(parameters)
        expected_parts = circuit_parts(reference, backend.num_qubits, 0)
        assert len(parts) == len(expected_parts) and all(
            actual_op.name == expected_op.name
            and actual_wires == expected_wires
            and np.allclose(
                [numeric_value(param) for param in actual_op.params],
                [numeric_value(param) for param in expected_op.params],
                atol=1e-12,
                rtol=0,
            )
            for (actual_op, actual_wires, _), (expected_op, expected_wires, _) in zip(
                parts, expected_parts, strict=True
            )
        ), "Estimator circuit differs from the pinned physical instruction stream"
        expected = SparsePauliOp.from_sparse_list(
            [("Z", [reference.layout.final_index_layout()[4]], 1.0)],
            num_qubits=backend.num_qubits,
        )
        assert final[4] == reference.layout.final_index_layout()[4], (
            "Incorrect physical placement of the observed qubit"
        )
        assert (
            type(observable) is SparsePauliOp
            and observable.num_qubits == backend.num_qubits
            and len(observable) <= 64
            and np.isfinite(observable.coeffs).all()
        ), "Incorrect mapped Z observable"
        assert pauli_residual(observable, expected) <= 1e-12, "Incorrect mapped Z observable"
        pub = estimator.run([(reference, expected)]).result()[0]
        target_value = pub.data.evs.item()
        if pub.metadata.get("shots") != 4096 or not isfinite(target_value):
            raise RuntimeError("Local estimator returned an unexpected shot count or value")
        if type(claim) is np.ndarray and claim.ndim == 0:
            claim = claim.item()
        assert (
            isinstance(claim, Real)
            and type(claim) is not bool
            and isfinite(claim)
            and abs(float(claim) - target_value) <= 1e-12
        ), "Incorrect seeded estimator expectation"


def check_interference(candidate):
    source = QuantumCircuit(2)
    source.h(0)
    source.cx(0, 1)
    source.h(0)
    parts = circuit_parts(candidate(), 2, 0, max_operations=64)
    assert all(isinstance(operation, Gate) for operation, _, _ in parts), (
        "Interferometer requires a unitary circuit"
    )
    gates = [(operation, wires) for operation, wires, _ in parts]
    check_action(source, gates, [0, 1], [0, 1], dense=True)


def zeno_probabilities(cycles, repeat_observation):
    if not repeat_observation:
        return (0.0, 1.0, 0.0)
    flip = sin(pi / (2 * cycles)) ** 2
    current_zero = all_zero = 1.0
    for _ in range(cycles):
        current_zero = (1 - flip) * current_zero + flip * (1 - current_zero)
        all_zero *= 1 - flip
    return (all_zero, current_zero - all_zero, 1 - current_zero)


def check_repeated_observation(candidate):
    cases = (
        (True, 25, False),
        (False, 25, False),
        (True, 3, True),
        (False, 3, True),
        (True, 50, True),
        (True, 2, True),
        (False, 50, True),
    )
    for repeat, cycles, explicit in cases:
        result = candidate(repeat, cycles) if explicit else candidate(repeat)
        assert type(result) in (tuple, list) and len(result) == 2, (
            "Return a pair with the simulated circuit and event probabilities"
        )
        circuit, claim = result
        width = cycles + 1 if repeat else 1
        operations = 2 * cycles + 1 if repeat else cycles + 1
        assert (
            type(circuit) is QuantumCircuit
            and circuit.num_clbits == width
            and len(circuit._data) == operations
        ), "Incorrect cycle count or classical width"
        parts = circuit_parts(circuit, 1, width, max_operations=operations)
        angle = pi / cycles
        index = 0
        for i in range(cycles):
            operation, wires, clbits = parts[index]
            assert (
                operation.base_class is RYGate
                and wires == (0,)
                and not clbits
                and len(operation.params) == 1
                and numeric(operation.params[0])
                and abs(numeric_value(operation.params[0]) - angle) <= 1e-12
            ), "Incorrect cycle rotation angle or operand"
            index += 1
            if repeat:
                operation, wires, clbits = parts[index]
                assert operation.base_class is Measure and wires == (0,) and clbits == (i,), (
                    "Incorrect intermediate observation destination"
                )
                index += 1
        operation, wires, clbits = parts[index]
        assert operation.base_class is Measure and wires == (0,) and clbits == (width - 1,), (
            "Incorrect terminal observation destination"
        )
        expected = zeno_probabilities(cycles, repeat)
        assert (
            (type(claim) in (tuple, list) or (type(claim) is np.ndarray and claim.ndim == 1))
            and len(claim) == 3
            and all(
                isinstance(value, Real)
                and type(value) is not bool
                and isfinite(value)
                and 0 <= value <= 1
                and abs(float(value) - target) <= 1e-10
                for value, target in zip(claim, expected, strict=True)
            )
        ), "Incorrect exact event probabilities"


def check(candidate):
    if version("qiskit") != "2.4.2" or version("qiskit-ibm-runtime") != "0.45.0":
        raise RuntimeError("Expected pinned Qiskit compilation environment")
    assert callable(candidate), "Expected a benchmark entry point"
    number = TRANSPILATION_TASK  # noqa: F821 - provided by the source-bound recipe
    if number == 35:
        check_estimator(candidate)
    elif number == 49:
        check_interference(candidate)
    elif number == 68:
        check_repeated_observation(candidate)
    elif number in (102, 104):
        check_ranking(candidate, number)
    elif number == 25:
        check_routed(candidate)
    elif number == 16:
        target = FakeCairoV2()
        for i in range(6):
            check_compiled(cairo_input(i), candidate(cairo_input(i)), target, number, supplied=True)
    elif number == 22:
        target = FakeAuckland()
        for i in range(5):
            result = candidate() if i == 0 else candidate(auckland_input(i))
            check_compiled(auckland_input(i), result, target, number, supplied=i != 0)
    else:
        if number == 18:
            source, target = ghz(10), FakeSydneyV2()
            source.measure_all()
        elif number == 19:
            source, target = ghz(11), FakeTorontoV2()
            source.barrier()
        else:
            source, target = ghz(2), FakeOslo()
        check_compiled(source, candidate(), target, number)
