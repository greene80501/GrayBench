"""Protected circuit preparation and inspector-owned sampling conditions."""

from textwrap import indent

from graybench.graph_limits import GraphLimits
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.trusted_observation import COUNT_LAYOUTS
from graybench.upstream import UpstreamJudge

SEEDED_COUNT_RECIPES = {
    "qhe1-trusted-bell-counts-graph-v1": (1, "run_bell_state_simulator"),
    "qhe15-trusted-belem-counts-graph-v1": (15, "noisy_bell"),
    "qhe31-trusted-seeded-bell-counts-graph-v1": (31, "sampler_qiskit"),
    "qhe33-trusted-seeded-circuit-batch-graph-v1": (33, "run_multiple_sampler"),
    "qhe40-trusted-vector-counts-graph-v1": (40, "init_random_3qubit"),
    "qhe96-trusted-kyoto-counts-graph-v1": (96, "bell_state_noisy"),
}
SOURCE_RECORDS = {
    (1, "normal"): (
        "30376cfac1b0cb57a3693c1ddd9663fab834c93117cb48a8233ea15636b124b5",
        "00f7cf96d9632433d4b2a820fe7723652d88066647f09abf2a0a42a58bf2e3fd",
    ),
    (15, "normal"): (
        "5ac412dfb946a4265054bf7b0f4a2ff28209095ea11ae6b9c12c3e7e67ed7416",
        "1a2ded0d45e6d7564d3b77e46163af6f7478e239ea8408c47bed4e79703e0a60",
    ),
    (31, "normal"): (
        "755fac671d9d406500f2340fa5c6b8699b84ac0a74f3bb2c8555138e0244e628",
        "6a815f7689cf07a21682ce5a01791c1a553370e734ca2c4c6704d82af2f68829",
    ),
    (33, "normal"): (
        "90b75f719b4d926ebdc454fe492b8679655f1301b55aded1db7027e7285ca5d4",
        "93990291162f50e3b06f6cdd5de2e970358801f5f19769492a385a525e0ce33e",
    ),
    (40, "normal"): (
        "b9f1092d1afc270bb48995c50eec5721a712f8a443f3c3b9e08cf9e4b9de316c",
        "14dd19f64dcc7bf505ad4dc291be12326b0ea0507db437c314cd16b90b5a0338",
    ),
    (96, "normal"): (
        "05b9cdb368ce6ae33a405dc515fb46bdd9d5349ec54fe7573dd3a9f75879c270",
        "79598ef683ef18dee6248b676e4b23bc59e3d083d6fa812ad14fc1387d0047b4",
    ),
    (1, "hard"): (
        "019ee7770e01996d30cddc71224bbb42e93647484a9e9fc2cd9b59753862d10e",
        "b1998c3de208a6d9c98bd2aa6d59450f1d6829f68fe9a203ac21b19f76c3321d",
    ),
    (15, "hard"): (
        "81ba57e53e74f35514ec99a177cdfae66b9adb1221931be9019587338fbfaa12",
        "2f51a3b4a03192644a4f8d1620f57f2fef8166dbf54c10cdd845d4b5c41c17cf",
    ),
    (31, "hard"): (
        "84cc81ea374311c63d5f905317ef5d224f648b840abcb2b6dcf00e791fb61c54",
        "73df55f6177b98c48b85db5f843c06b5e9fc7cfbde143511461ac699ff167587",
    ),
    (33, "hard"): (
        "870ac1e842207c807462ffa69177ceda3dd9fbe67be4261779906d5f70e12d96",
        "92eb5e0d92786ebd91dab74d536c5fc284e847dbbda2143ffc28f695a2528d69",
    ),
    (40, "hard"): (
        "69415ff9f757cfdff2bdc6a9246c5307efbb29425032075c21e4885241a137ea",
        "b52a8cb2d51a7a20faf5c779b80389530dbbaf2d1e5f91accdc7d1807c3c3e9e",
    ),
    (96, "hard"): (
        "b5e3a57ff6071c8a65cdbd3bb57d975a78677dafc9cdb54bab080eb2eefef1f6",
        "70dfc645d59d10679964411a4c617cdfa2975528c001bb95f7ae307fa927d1e7",
    ),
}
POLICIES = {
    1: "qhe-two-qubit-1000-counts-v1",
    15: "qhe-two-qubit-1000-counts-v1",
    31: "qhe-two-qubit-1024-counts-v1",
    33: "qhe-two-circuit-1024-counts-v1",
    40: "qhe-three-qubit-1024-counts-v1",
    96: "qhe-two-qubit-1024-counts-v1",
}
LIMIT = 16 * 1024 * 1024
LIMITS = GraphLimits(message_bytes=LIMIT, depth=128)
SNAPSHOT_FILES = {
    15: {
        "conf_belem.json": "171ee3f6674b62c25c3f1c9dcc956246df4b1c9df5335d554d142da4a13f1cd6",
        "props_belem.json": "9d57659789cff7aadab4dd870b07efaa9b01dd6602b6e44b663c8e2409e78169",
    },
    96: {
        "conf_kyoto.json": "548333db6f1d9040c18c79eb68229bafa202c656d26281c5fb2e0cf21058de2b",
        "props_kyoto.json": "95f71c6656f9fffb436b9ab68461d475d5cff9dbabcb30f23c04a5a69cfc32c7",
    },
}
BACKENDS = {
    1: ("AerSimulator", 1),
    15: ("AerSimulator.from_backend(FakeBelemV2)", 1),
    31: ("AerSimulator", 0),
    33: ("AerSimulator", 0),
    40: ("AerSimulator", 0),
    96: ("FakeKyoto in Runtime local mode", 1),
}
PACKAGES = {"qiskit": "2.4.2", "qiskit-aer": "0.17.0", "qiskit-ibm-runtime": "0.45.0"}
COMMON = (
    " Prepare the circuit with no classical bits or measurements. Use graph-supported "
    "finite numeric unitary gates, optional barriers, and global phase. Explicit definitions "
    "are expanded in operand order to depth 16 and at most 256 visited instructions, including "
    "wrappers and barriers. The judge verifies action at absolute tolerance 1e-10 and zero "
    "relative tolerance, allowing one global phase. It rebuilds the circuit with the validated "
    "operations, discards barriers and overall phases, and measures each qubit into the "
    "same-index classical bit. Qubit 0 is the rightmost displayed bit. The judge runs the "
    "pinned local Runtime Sampler with simulation and transpilation seeds 42. With sample "
    "provided, read the supplied single-shot sequence data or its histogram and return "
    "nonzero counts as a plain Python dict of bitstrings to positive Python integers. "
    "The count conversion must work independently of circuit preparation and accept any "
    "valid sample with the declared shape. The runtime is Qiskit 2.4.2, Aer 0.17.0 "
    "and Runtime Sampler 0.45.0. The graph message, state and cumulative output limits "
    "are each 16 MiB. Graph depth is 128, with 100,000 nodes and edges and 512 KiB each "
    "for array and matrix storage."
)
BELL_BODY = """if sample is not None:
    return sample[0].data.meas.get_counts()
circuit = QuantumCircuit(2)
circuit.h(0)
circuit.cx(0, 1)
return circuit
"""
BATCH_BODY = """from qiskit.circuit.random import random_circuit
if sample is not None:
    return [pub.data.c.get_counts() for pub in sample]
return tuple(random_circuit(2, 2, seed=seed) for seed in (0, 1))
"""
VECTOR_BODY = """if sample is not None:
    return sample[0].data.meas.get_counts()
circuit = QuantumCircuit(3)
circuit.initialize(desired_vector, range(3))
return circuit
"""


def contract(number):
    register = "c" if number == 33 else "meas"
    _, shots, _, _ = COUNT_LAYOUTS[POLICIES[number]]
    backend, level = BACKENDS[number]
    if number == 33:
        task = (
            "With sample=None, return a two-item tuple or list of two-qubit circuits "
            "from Qiskit's random_circuit(2, 2, seed=seed), in the order of seeds 0 and 1. "
            "Equivalent complete operators are allowed. With sample provided, return a "
            "two-item list of counts in that same PUB order."
        )
    elif number == 40:
        task = (
            "With sample=None, accept desired_vector as a normalized list of eight complex "
            "amplitudes and return its three-qubit pure preparation from |000>. "
            "Whole-register Initialization using amplitudes, state labels or a basis "
            "index is allowed. A forward StatePreparation may be used on |000>. "
            "With sample provided, desired_vector is None."
        )
    else:
        task = (
            "With sample=None, return a two-qubit circuit preparing phi-plus "
            "(|00> + |11>)/sqrt(2) from |00>."
        )
    return (
        task + COMMON + f" The judge uses register {register}, {shots} shots per circuit, "
        f"optimization level {level}, and {backend}."
    )


CHECK = """def check(candidate):
    from collections import Counter
    from hashlib import sha256
    from importlib.metadata import version
    from pathlib import Path

    import numpy as np
    from qiskit import ClassicalRegister, QuantumCircuit
    from qiskit.circuit import Barrier, CircuitInstruction, ControlledGate, Gate, Instruction
    from qiskit.circuit.library import GlobalPhaseGate, Initialize, StatePreparation, UnitaryGate
    from qiskit.circuit.random import random_circuit
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Operator, Statevector
    from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
    from qiskit_aer import AerSimulator
    from qiskit_ibm_runtime import Sampler, SamplerOptions

    from graybench.graph_control_flow import native_operation

    number, width, shots, control, level, snapshot, packages = TRUSTED_SAMPLER_SPEC
    if any(version(name) != wanted for name, wanted in packages.items()):
        raise RuntimeError('Expected the pinned Qiskit, Aer and local Runtime versions')
    register = 'c' if number == 33 else 'meas'
    tolerance = 1e-10

    def close(actual, expected):
        return np.allclose(actual, expected, atol=tolerance, rtol=0)

    def equivalent(actual, expected):
        overlap = np.vdot(expected, actual)
        return abs(overlap) > 0 and close(actual, expected * (overlap / abs(overlap)))

    def initialization(item):
        raw = item.params
        size = 1 << width
        try:
            if len(raw) == width and all(type(label) is str for label in raw):
                assert all(len(label) == 1 and label in '01+-rl' for label in raw), (
                    'Invalid state initialization label'
                )
                return Statevector.from_label(''.join(raw)).data
            if len(raw) == 1:
                index = complex(raw[0])
                assert index.imag == 0 and index.real.is_integer() and 0 <= index.real < size, (
                    'Invalid state initialization index'
                )
                return Statevector.from_int(int(index.real), size).data
            vector = np.array(raw, dtype=complex)
        except (OverflowError, TypeError, ValueError, QiskitError) as error:
            raise AssertionError('Invalid initialization data') from error
        assert vector.shape == (size,) and np.isfinite(vector).all(), (
            'Invalid initialization vector'
        )
        assert close(np.vdot(vector, vector), 1), 'Initialization vector is not normalized'
        return vector / np.linalg.norm(vector)

    def validate(circuit):
        assert isinstance(circuit, QuantumCircuit), 'Expected a preparation circuit'
        measured = QuantumCircuit(width)
        state = Statevector.from_int(0, 1 << width)
        action = Operator(np.eye(1 << width)) if number == 33 else None
        remaining = 256

        def inspect_graph(body, mapping, depth=0):
            nonlocal remaining, state, action
            assert depth <= 16, 'Preparation definition is too deep'
            _ = body.data
            data = body._data
            intrinsic = data.copy_empty_like()
            assert intrinsic.num_qubits == len(mapping) and not intrinsic.num_clbits, (
                'Incorrect preparation width or classical bits'
            )
            assert not QuantumCircuit._from_circuit_data(data).num_parameters, (
                'Unbound preparation parameters'
            )
            assert np.isfinite(float(data.global_phase)), 'Nonfinite preparation phase'
            remaining -= len(data)
            assert remaining >= 0, 'Too many preparation instructions'
            positions = dict(zip(intrinsic.qubits, mapping, strict=True))
            for item in data:
                operation = native_operation(item, intrinsic)
                wires = tuple(positions[bit] for bit in item.qubits)
                assert not item.clbits and operation.num_qubits == len(wires), (
                    'Incorrect preparation operands'
                )
                if operation.base_class is Barrier:
                    continue
                if operation.base_class is GlobalPhaseGate:
                    assert np.isfinite(float(item.params[0])), 'Nonfinite preparation phase'
                    continue
                if type(operation) in (Initialize, StatePreparation) and number == 40:
                    assert len(wires) == width, 'Expected whole-register initialization'
                    if type(operation) is StatePreparation:
                        assert operation._inverse is False and equivalent(
                            state.data, Statevector.from_int(0, 1 << width).data,
                        ), 'Expected forward StatePreparation on the all-zero state'
                    vector = initialization(item)
                    reset = np.zeros(1 << width, dtype=complex)
                    for index, value in enumerate(vector):
                        placed = sum(1 << wire for j, wire in enumerate(wires) if index >> j & 1)
                        reset[placed] = value
                    state = Statevector(reset)
                    measured.initialize(vector, wires)
                    continue
                assert isinstance(operation, Gate) or type(operation) is Instruction, (
                    'Expected unitary preparation instructions'
                )
                if isinstance(operation, ControlledGate):
                    controls = operation.num_ctrl_qubits
                    assert 1 <= controls < len(wires) and 0 <= operation.ctrl_state < 1 << controls
                kind = getattr(operation.base_class, '_standard_gate', None)
                if item.is_standard_gate() or kind is not None or type(operation) is UnitaryGate:
                    try:
                        matrix = item.matrix
                    except (TypeError, ValueError, QiskitError) as error:
                        raise AssertionError('Invalid preparation gate matrix') from error
                    if matrix is not None:
                        size = 1 << len(wires)
                        assert (
                            matrix.shape == (size, size) and np.isfinite(matrix).all()
                            and close(matrix.conj().T @ matrix, np.eye(size))
                        ), 'Expected finite unitary preparation action'
                        unitary = Operator(matrix)
                        if action is not None:
                            action = action.compose(unitary, qargs=wires)
                        state = state.evolve(unitary, qargs=wires)
                        qubits = tuple(measured.qubits[wire] for wire in wires)
                        if item.is_standard_gate():
                            measured._data.append(
                                CircuitInstruction.from_standard(kind, qubits, item.params)
                            )
                        else:
                            measured.unitary(matrix, wires)
                        continue
                definition = operation.definition
                assert isinstance(definition, QuantumCircuit), 'Missing unitary definition'
                inspect_graph(definition, wires, depth + 1)

        inspect_graph(circuit, tuple(range(width)))
        return measured, state.data, action.data if action is not None else None

    def sampler_backend(calibration):
        if calibration or not snapshot:
            return AerSimulator(max_parallel_threads=1)
        from qiskit_ibm_runtime.fake_provider import FakeBelemV2, FakeKyoto

        backend_type = FakeBelemV2 if number == 15 else FakeKyoto
        locations = Path(backend_type.dirname)
        if any(sha256((locations / name).read_bytes()).hexdigest() != expected
               for name, expected in snapshot.items()):
            raise RuntimeError('Backend noise snapshot differs from the pinned files')
        backend = backend_type()
        if number == 15:
            return AerSimulator.from_backend(backend, max_parallel_threads=1)
        return backend

    def get_samples(preparations, calibration=False):
        try:
            backend = sampler_backend(calibration)
            settings = SamplerOptions()
            settings.simulator.seed_simulator = 42
            sampler = Sampler(mode=backend, options=settings)
            manager = generate_preset_pass_manager(
                optimization_level=level, backend=backend, seed_transpiler=42,
            )
            compiled = []
            for circuit in preparations:
                circuit.add_register(ClassicalRegister(width, register))
                circuit.measure(range(width), range(width))
                compiled.append(manager.run(circuit))
            result = sampler.run(compiled, shots=shots).result()
            if len(result) != len(preparations):
                raise RuntimeError('Sampler returned the wrong batch size')
            ordered = []
            for pub in result:
                if tuple(pub.data.keys()) != (register,):
                    raise RuntimeError('Sampler returned unexpected register data')
                field = pub.data[register]
                sequence = field.get_bitstrings()
                if field.num_bits != width or field.num_shots != shots or len(sequence) != shots:
                    raise RuntimeError('Sampler returned the wrong bit or shot count')
                if any(type(bit) is not str or len(bit) != width or set(bit) - {'0','1'}
                       for bit in sequence):
                    raise RuntimeError('Sampler returned invalid bitstrings')
                ordered.append(sequence)
        except (
            AssertionError, AttributeError, KeyError, TypeError, ValueError, QiskitError,
        ) as exc:
            raise RuntimeError('Trusted local sampling failed its runtime contract') from exc
        return result, ordered

    def read_counts(preparations, calibration=False):
        sample, ordered = get_samples(preparations, calibration)
        expected = [dict(Counter(sequence)) for sequence in ordered]
        if calibration and expected != [{text: shots} for text in control]:
            raise RuntimeError('Trusted calibration failed to prepare its basis outcomes')
        submitted = candidate(None, sample) if number == 40 else candidate(sample)
        if number == 33:
            assert type(submitted) is list and len(submitted) == len(expected), (
                'Expected ordered list of counts dictionaries'
            )
            records = submitted
        else:
            records = [submitted]
        for record, histogram in zip(records, expected, strict=True):
            assert type(record) is dict, 'Expected a plain counts dictionary'
            assert all(type(value) is int and value > 0 for value in record.values()), (
                'Counts require positive integer values'
            )
            assert record == histogram, 'Incorrect counts from the trusted sampler result'
        return ordered

    def make_basis(label):
        circuit = QuantumCircuit(width)
        for qubit, bit in enumerate(reversed(label)):
            if bit == '1':
                circuit.x(qubit)
        return circuit

    def vectors():
        root = np.sqrt(8)
        old = [.25j, 1/root, .25+.25j, 0j, 0j, (1+2j)/root, .25, 0j]
        conjugate = [complex(value).conjugate() for value in old]
        basis = [complex(j == 3) for j in range(8)]
        superposition = [complex(j == 0) + 1j * (j == 5) for j in range(8)]
        positive = [amplitude / np.sqrt(2) for amplitude in superposition]
        negative = [amplitude.conjugate() for amplitude in positive]
        return [tuple(complex(value) for value in vector)
                for vector in (old, conjugate, basis, positive, negative)]

    expected_batch = []
    if number == 33:
        for seed in (0, 1):
            _, _, operator = validate(random_circuit(2, 2, seed=seed))
            expected_batch.append(operator)
    observations = [read_counts([make_basis(label) for label in control], calibration=True)]
    if number == 33:
        result = candidate()
        assert type(result) in (tuple, list) and len(result) == 2, (
            'Expected an ordered pair of preparation circuits'
        )
        prepared = []
        for circuit, expected in zip(result, expected_batch, strict=True):
            measured, _, operator = validate(circuit)
            assert equivalent(operator, expected), 'Incorrect seeded circuit operator'
            prepared.append(measured)
        observations.append(read_counts(prepared))
    elif number == 40:
        for vector in vectors():
            measured, state, _ = validate(candidate(list(vector)))
            assert equivalent(state, np.array(vector)), 'Incorrect requested vector state'
            observations.append(read_counts([measured]))
    else:
        measured, state, _ = validate(candidate())
        expected = np.array([1, 0, 0, 1]) / np.sqrt(2)
        assert equivalent(state, expected), 'Incorrect phi-plus Bell state'
        observations.append(read_counts([measured]))
    return observations
"""


def revised_task(task, recipe):
    number, entry = SEEDED_COUNT_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    args = "desired_vector=None, sample=None" if number == 40 else "sample=None"
    prefix = "from qiskit import QuantumCircuit\n" + f"def {entry}({args}):\n"
    requirement = contract(number)
    body = VECTOR_BODY if number == 40 else BATCH_BODY if number == 33 else BELL_BODY
    reference = indent(body, "    ")
    if suite == "normal":
        prompt = prefix + f'    """{requirement}"""\n'
    else:
        prompt = requirement + f" Implement {entry}({args}) in Python."
        reference = prefix + reference
    width, shots, control, _ = COUNT_LAYOUTS[POLICIES[number]]
    spec = (
        number,
        width,
        shots,
        control,
        BACKENDS[number][1],
        SNAPSHOT_FILES.get(number),
        PACKAGES,
    )
    checker = CHECK.replace("TRUSTED_SAMPLER_SPEC", repr(spec))
    if task.digest == pinned:
        return task.model_copy(
            update={
                "public": task.public.model_copy(update={"prompt": prompt}),
                "canonical_solution": reference,
                "upstream_test": checker,
            }
        )
    context = task.model_dump(mode="json")
    del context["public"]["prompt"]
    del context["canonical_solution"]
    del context["upstream_test"]
    if (
        task.public.prompt == prompt
        and task.canonical_solution == reference
        and task.upstream_test == checker
        and identity(context) == context_digest
    ):
        return task
    raise ValueError("Expected the exact pinned count task or its exact protected revision")


class SeededCountJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        self.number, _ = SEEDED_COUNT_RECIPES[recipe]
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", LIMITS) != LIMITS
            or kwargs.pop("graph_state_limit", None) not in (None, LIMIT)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", LIMIT) != LIMIT
        ):
            raise ValueError(
                "Seeded count checks require their frozen graph and observation limits"
            )
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            graph_limits=LIMITS,
            output_limit=LIMIT,
            trusted_observation_policy=POLICIES[self.number],
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.recipe)

    def configuration(self, task):
        if self.revise(task) != task:
            raise ValueError("Revise the count task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        backend, optimization = BACKENDS[self.number]
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[self.number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": contract(self.number),
            "sampler": {
                "backend": backend,
                "optimization_level": optimization,
                "seed_simulator": 42,
                "seed_transpiler": 42,
                "shots": COUNT_LAYOUTS[POLICIES[self.number]][1],
                "packages": dict(PACKAGES),
                "snapshot_files": dict(SNAPSHOT_FILES.get(self.number, {})),
            },
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
