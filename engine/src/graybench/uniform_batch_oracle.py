"""Judge-only source loaded into the trusted task payload."""

from collections import Counter
from contextlib import nullcontext
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

import numpy as np
from qiskit import ClassicalRegister, QuantumCircuit
from qiskit.circuit import Barrier, CircuitInstruction, ControlledGate, Gate, Instruction
from qiskit.circuit.library import GlobalPhaseGate
from qiskit.circuit.random import random_circuit
from qiskit.exceptions import QiskitError
from qiskit.quantum_info import Operator, Statevector
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_aer import AerSimulator
from qiskit_ibm_runtime import Batch, SamplerOptions, SamplerV2
from qiskit_ibm_runtime.fake_provider import FakeAlgiers, FakeManilaV2

from graybench.graph_control_flow import native_operation

TOLERANCE = 1e-10
SAMPLER_SPEC = None


def close(actual, expected):
    return np.allclose(actual, expected, atol=TOLERANCE, rtol=0)


def equivalent(actual, expected):
    overlap = np.vdot(expected, actual)
    return abs(overlap) > 0 and close(actual, expected * (overlap / abs(overlap)))


def preparation(circuit, width, compare_operator):
    """Evaluate the intrinsic operations and rebuild the circuit sent to the simulator."""
    rebuilt = QuantumCircuit(width)
    state = Statevector.from_int(0, 1 << width)
    operator = Operator(np.eye(1 << width)) if compare_operator else None
    remaining = 256

    def append(body, wires, depth):
        nonlocal remaining, state, operator
        assert isinstance(body, QuantumCircuit), "Expected a preparation circuit"
        assert depth <= 16, "Preparation definitions exceed the depth limit"
        _ = body.data
        data = body._data
        intrinsic = data.copy_empty_like()
        assert intrinsic.num_qubits == len(wires) and intrinsic.num_clbits == 0, (
            "Incorrect preparation width or classical bits"
        )
        assert not QuantumCircuit._from_circuit_data(data).num_parameters, (
            "Unbound preparation parameters"
        )
        assert np.isfinite(float(data.global_phase)), "Invalid global phase"
        remaining -= len(data)
        assert remaining >= 0, "Too many preparation instructions"
        positions = dict(zip(intrinsic.qubits, wires, strict=True))
        for item in data:
            operation = native_operation(item, intrinsic)
            if operation.base_class is Barrier:
                continue
            if operation.base_class is GlobalPhaseGate:
                assert np.isfinite(float(item.params[0])), "Invalid global phase"
                continue
            operands = tuple(positions[bit] for bit in item.qubits)
            assert not item.clbits and operation.num_qubits == len(operands), (
                "Incorrect preparation operands"
            )
            assert isinstance(operation, Gate) or type(operation) is Instruction, (
                "Expected a unitary preparation instruction"
            )
            if isinstance(operation, ControlledGate):
                controls = operation.num_ctrl_qubits
                assert 1 <= controls < len(operands) and 0 <= operation.ctrl_state < 1 << controls
            try:
                matrix = item.matrix
            except (QiskitError, TypeError, ValueError, OverflowError) as exc:
                raise AssertionError("Invalid preparation gate matrix") from exc
            if matrix is None:
                definition = operation.definition
                assert isinstance(definition, QuantumCircuit), "Missing unitary gate definition"
                append(definition, operands, depth + 1)
                continue
            size = 1 << len(operands)
            assert (
                matrix.shape == (size, size)
                and np.isfinite(matrix).all()
                and close(matrix.conj().T @ matrix, np.eye(size))
            ), "Expected finite unitary preparation action"
            gate = Operator(matrix)
            if operator is not None:
                operator = operator.compose(gate, qargs=operands)
            state = state.evolve(gate, qargs=operands)
            if item.is_standard_gate():
                kind = operation.base_class._standard_gate
                bits = tuple(rebuilt.qubits[index] for index in operands)
                rebuilt._data.append(CircuitInstruction.from_standard(kind, bits, item.params))
            else:
                rebuilt.unitary(matrix, operands)

    append(circuit, tuple(range(width)), 0)
    return rebuilt, state.data, operator.data if operator is not None else None


def validate_preparations(number, submitted, width, names):
    if number in (47, 48):
        circuit, state, _ = preparation(submitted, width, False)
        assert close(np.abs(state) ** 2, 1 / (1 << width)), (
            "Uniform computational-basis probabilities are required"
        )
        return [circuit]
    if number == 34:
        assert type(submitted) is dict and submitted.keys() == set(names), (
            "Expected all four named Bell preparation circuits"
        )
        states = ([1, 0, 0, 1], [1, 0, 0, -1], [0, 1, 1, 0], [0, 1, -1, 0])
        result = []
        for name, expected in zip(names, states, strict=True):
            circuit, state, _ = preparation(submitted[name], width, False)
            assert equivalent(state, np.asarray(expected) / np.sqrt(2)), (
                f"Incorrect Bell state for {name}"
            )
            result.append(circuit)
        return result
    assert type(submitted) in (tuple, list) and len(submitted) == 6, (
        "Expected six seeded preparation circuits"
    )
    expected = Operator(random_circuit(3, 2, seed=17)).data
    result = []
    for index, item in enumerate(submitted):
        circuit, _, actual = preparation(item, width, True)
        assert equivalent(actual, expected), f"Incorrect seeded circuit at index {index}"
        result.append(circuit)
    return result


def basis_preparations(labels):
    circuits = []
    for label in labels:
        circuit = QuantumCircuit(len(label))
        for wire, digit in enumerate(reversed(label)):
            if digit == "1":
                circuit.x(wire)
        circuits.append(circuit)
    return circuits


def sample_groups(preparations, shots, spec, calibration):
    backend_name, level, transpiler_seed, simulator_seed, snapshot = spec["runtime"]
    width = spec["width"]
    register = spec["register"]
    if calibration or snapshot is None:
        backend = AerSimulator(max_parallel_threads=1)
    else:
        backend_type = {"FakeAlgiers": FakeAlgiers, "FakeManilaV2": FakeManilaV2}[backend_name]
        locations = Path(backend_type.dirname)
        for name, expected in snapshot.items():
            if sha256((locations / name).read_bytes()).hexdigest() != expected:
                raise RuntimeError("Backend noise snapshot differs from the pinned files")
        backend = backend_type()
    context = Batch(backend=backend) if snapshot and not calibration else nullcontext(backend)
    try:
        options = SamplerOptions()
        options.simulator.seed_simulator = simulator_seed
        manager = generate_preset_pass_manager(
            optimization_level=level,
            backend=backend,
            seed_transpiler=transpiler_seed,
        )
        compiled = []
        for circuit in preparations:
            circuit.add_register(ClassicalRegister(width, register))
            circuit.measure(range(width), range(width))
            compiled.append(manager.run(circuit))
        results, ordered = [], []
        group_size = spec["pubs_per_job"]
        with context as mode:
            sampler = SamplerV2(mode=mode, options=options)
            for start in range(0, len(compiled), group_size):
                result = sampler.run(compiled[start : start + group_size], shots=shots).result()
                if len(result) != group_size:
                    raise RuntimeError("Unexpected sampler PUB count")
                results.append(result)
                job = []
                ordered.append(job)
                for pub in result:
                    if tuple(pub.data.keys()) != (register,):
                        raise RuntimeError("Unexpected sampler register")
                    data = pub.data[register]
                    sequence = data.get_bitstrings()
                    if data.num_bits != width or data.num_shots != shots or len(sequence) != shots:
                        raise RuntimeError("Unexpected sampler dimensions")
                    if any(
                        type(shot) is not str or len(shot) != width or set(shot) - {"0", "1"}
                        for shot in sequence
                    ):
                        raise RuntimeError("Sampler returned invalid bitstrings")
                    job.append(sequence)
    except (AssertionError, AttributeError, KeyError, TypeError, ValueError, QiskitError) as exc:
        raise RuntimeError("Trusted local sampling failed its runtime contract") from exc
    return results, ordered


def assert_histogram(actual, expected):
    assert type(actual) is dict, "Expected a plain counts dictionary"
    assert all(type(n) is int and n > 0 for n in actual.values()), (
        "Histogram counts must be positive Python integers"
    )
    assert actual == expected, "Incorrect counts from the trusted sampler result"


def verify_decoding(candidate, preparations, shots, spec, *, calibration=False):
    number, names = spec["task"], spec["bell_names"]
    results, groups = sample_groups(preparations, shots, spec, calibration)
    ordered = [sequence for job in groups for sequence in job]
    if calibration and ordered != [[label] * shots for label in spec["calibration"]]:
        raise RuntimeError("Trusted calibration did not prepare the expected basis outcomes")
    if number == 47:
        counts = Counter(ordered[0])
        expected = {"Heads": counts["0"], "Tails": counts["1"]}
        actual = candidate(shots, results[0])
        assert type(actual) is dict and all(type(n) is int and n >= 0 for n in actual.values()), (
            "Coin counts require plain Python integers including zero"
        )
        assert actual == expected, "Incorrect coin counts from the trusted sampler result"
    elif number == 48:
        expected = [int(shot, 2) for shot in ordered[0]]
        actual = candidate(shots, results[0])
        assert type(actual) is list and all(type(n) is int for n in actual), (
            "Expected a plain list of Python integers"
        )
        assert actual == expected, "Incorrect ordered byte results"
    elif number == 34:
        expected = [dict(Counter(sequence)) for sequence in ordered]
        actual = candidate(dict(zip(names, results, strict=True)))
        assert type(actual) is dict and actual.keys() == set(names), (
            "Expected one counts dictionary per named Bell result"
        )
        for name, histogram in zip(names, expected, strict=True):
            assert_histogram(actual[name], histogram)
    else:
        actual = candidate(tuple(results))
        assert type(actual) is list and len(actual) == 2, "Expected two ordered batches"
        assert all(type(batch) is list and len(batch) == 3 for batch in actual), (
            "Expected three PUB results in each batch"
        )
        for record, sequence in zip(
            (row for batch in actual for row in batch), ordered, strict=True
        ):
            assert_histogram(record, dict(Counter(sequence)))
    return groups


def check(candidate):
    spec = SAMPLER_SPEC
    if any(version(name) != wanted for name, wanted in spec["packages"].items()):
        raise RuntimeError("Expected the pinned Qiskit, Aer and local Runtime versions")
    calibration = basis_preparations(spec["calibration"])
    observations = [
        verify_decoding(candidate, calibration, spec["calibration_shots"], spec, calibration=True)
    ]
    number = spec["task"]
    for shots in spec["shots"]:
        if number in (47, 48):
            submitted = candidate(shots)
            assert isinstance(submitted, QuantumCircuit), "Expected one preparation circuit"
        else:
            submitted = candidate()
        circuits = validate_preparations(number, submitted, spec["width"], spec["bell_names"])
        observations.append(verify_decoding(candidate, circuits, shots, spec))
    return observations
