"""Protected Task 14 sampling request with a judge-owned Aer execution."""

from graybench.graph_limits import GraphLimits
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.task14_sources import SOURCE_RECORDS
from graybench.trusted_observation import BELL_SHOTS
from graybench.upstream import UpstreamJudge

TRACK = "qhe14-bell-sampling-request-graph-v1"
CAPTURED_TRACK = "qhe14-bell-sampling-request-graph-v2"
REQUIREMENT = (
    "Return a plain Python dict with exactly three keys: 'circuit', 'optimization_level', "
    "and 'shots'. Set optimization_level to Python int 1 and shots to Python int 100. "
    "The circuit must be a plain Qiskit QuantumCircuit with two qubits, no classical bits "
    "or unbound parameters, and at most 64 top-level operations. Use numeric unitary "
    "Gate operations and optional barriers. Generic Gate and ControlledGate definitions "
    "are expanded to check their components, with at most 16 nested definition levels "
    "and 1024 visited instructions. Registered SDK operations are checked as primitives. Starting "
    "in |00>, the circuit must prepare (|00> + |11>)/sqrt(2). The judge checks the "
    "unitary and full pre-measurement density with absolute tolerance 1e-10 and zero "
    "relative tolerance. An overall global phase is allowed. The judge copies preparation "
    "onto its own qubits in circuit order, measures q0 into "
    "bit 0 and q1 into bit 1 of a register named meas, transpiles at the supplied level "
    "and runs the Qiskit Sampler on local Aer with the supplied shot count. The judge "
    "uses seed 42 for transpilation and simulation. Supply the request as data. "
    "The candidate does not run the sampler or return bitstrings. The protected "
    "Qiskit graph condition admits its registered data-only representation with a 16 MiB "
    "message and state limit, 100000 nodes and edges, 512 KiB arrays and matrices, and "
    "depth 128. Unsupported representations are reported separately."
)

CHECK = """def validate_request(value):
    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.circuit import Barrier, ControlledGate, Gate
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Operator

    assert type(value) is dict and set(value) == {'circuit', 'optimization_level', 'shots'}, (
        'Expected a circuit, optimization_level and shots request'
    )
    assert type(value['optimization_level']) is int and value['optimization_level'] == 1, (
        'Expected optimization level 1'
    )
    assert type(value['shots']) is int and value['shots'] == 100, 'Expected 100 shots'
    circuit = value['circuit']
    assert type(circuit) is QuantumCircuit, 'Expected a plain QuantumCircuit'
    assert circuit.num_qubits == 2 and circuit.num_clbits == 0, (
        'Expected exactly two qubits and no classical bits'
    )
    assert not circuit.parameters, 'Unbound preparation parameters'
    assert len(circuit.data) <= 64, 'Too many operations'
    tolerance = 1e-10
    visited = 0

    def unitary(value, width):
        try:
            matrix = Operator(value).data
        except (QiskitError, TypeError, ValueError, RecursionError, FloatingPointError) as error:
            raise AssertionError('Invalid numeric preparation operation') from error
        size = 2 ** width
        assert matrix.shape == (size, size) and np.isfinite(matrix).all(), (
            'Invalid operator shape or data'
        )
        assert (np.abs(matrix.real) <= 1 + tolerance).all(), 'Invalid or nonunitary operation'
        assert (np.abs(matrix.imag) <= 1 + tolerance).all(), 'Invalid or nonunitary operation'
        assert np.allclose(matrix.conj().T @ matrix, np.eye(size), atol=tolerance, rtol=0), (
            'Preparation operation is nonunitary'
        )
        return matrix

    def validate_operations(body, depth=0):
        nonlocal visited
        assert depth <= 16, 'Too many nested gate definitions'
        assert not body.parameters and not body.num_clbits, 'Invalid nested parameters or bits'
        for item in body.data:
            visited += 1
            assert visited <= 1024, 'Too many expanded operations'
            operation = item.operation
            assert isinstance(operation, (Gate, Barrier)) and not item.clbits, (
                'Expected only unitary preparation gates and barriers'
            )
            assert getattr(operation, 'condition', None) is None, 'Classical control'
            if isinstance(operation, Barrier):
                continue
            width = operation.num_qubits
            assert 1 <= width <= 2 and len(item.qubits) == width, 'Invalid gate width'
            if operation.base_class in (Gate, ControlledGate):
                definition = operation.definition
                assert type(definition) is QuantumCircuit and definition.num_qubits == width, (
                    'Invalid composite gate definition'
                )
                validate_operations(definition, depth + 1)
            unitary(operation, width)

    validate_operations(circuit)
    matrix = unitary(circuit, 2)
    actual = np.outer(matrix[:, 0], matrix[:, 0].conj())
    expected = np.zeros((4, 4), dtype=complex)
    expected[0, 0] = expected[0, 3] = expected[3, 0] = expected[3, 3] = 0.5
    assert np.allclose(actual, expected, atol=tolerance, rtol=0), 'Incorrect phi-plus Bell state'
    return circuit


def validate_samples(samples):
    if (
        type(samples) is not list or len(samples) != 100
        or any(type(shot) is not str or shot not in ('00', '11') for shot in samples)
    ):
        raise RuntimeError('Trusted Aer Sampler returned invalid phi-plus shot data')


def sample_request(circuit, optimization_level, shots):
    from importlib.metadata import version

    dependencies = (('qiskit', '2.4.2'), ('qiskit-aer', '0.17.0'),
                    ('qiskit-ibm-runtime', '0.45.0'))
    if any(version(package) != wanted for package, wanted in dependencies):
        raise RuntimeError('Task 14 requires its pinned sampler dependencies')

    from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
    from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
    from qiskit_aer import AerSimulator
    from qiskit_ibm_runtime import Sampler
    from qiskit_ibm_runtime.options import SamplerOptions

    backend = AerSimulator()
    measured = QuantumCircuit(QuantumRegister(2, 'q'), ClassicalRegister(2, 'meas'))
    measured.compose(circuit, qubits=(0, 1), inplace=True)
    measured.measure((0, 1), (0, 1))
    manager = generate_preset_pass_manager(
        optimization_level=optimization_level, backend=backend, seed_transpiler=42
    )
    compiled = manager.run(measured)
    options = SamplerOptions()
    options.simulator.seed_simulator = 42
    sampler = Sampler(mode=backend, options=options)
    data = sampler.run([compiled], shots=shots).result()[0].data
    return data.meas.get_bitstrings()


def check(candidate):
    request = candidate()
    assert type(request) is dict, 'Expected a sampling request, not sample data'
    circuit = validate_request(request)
    try:
        samples = sample_request(circuit, request['optimization_level'], request['shots'])
    except AssertionError as error:
        raise RuntimeError('Trusted sampler assertion failed') from error
    validate_samples(samples)
    return samples
"""

REFERENCE_BODY = """
    circuit = QuantumCircuit(2)
    circuit.h(0)
    circuit.cx(0, 1)
    return {"circuit": circuit, "optimization_level": 1, "shots": 100}
"""


def revised_task(task):
    suite = task.public.suite
    if suite not in SOURCE_RECORDS:
        raise ValueError("Expected the exact pinned Task 14 source")
    record = SOURCE_RECORDS[suite]
    source = task.model_copy(
        update={
            "public": task.public.model_copy(update={"prompt": record["prompt"]}),
            "upstream_test": record["test"],
            "canonical_solution": record["canonical_solution"],
        }
    )
    if source.digest != record["digest"]:
        raise ValueError("Expected the exact pinned Task 14 source")
    prefix = "from qiskit import QuantumCircuit\ndef bell_each_shot() -> dict:\n"
    prompt = (
        prefix + '    """' + REQUIREMENT + '"""'
        if suite == "normal"
        else "Implement bell_each_shot() with no arguments in Python. " + REQUIREMENT
    )
    revision = source.model_copy(
        update={
            "public": source.public.model_copy(update={"prompt": prompt}),
            "canonical_solution": REFERENCE_BODY if suite == "normal" else prefix + REFERENCE_BODY,
            "upstream_test": CHECK,
        }
    )
    if task.digest not in (source.digest, revision.digest):
        raise ValueError("Expected the exact pinned Task 14 source or its exact revision")
    return revision


class BellSamplingRequestJudge:
    def __init__(self, *, track=TRACK, **kwargs):
        if track not in (TRACK, CAPTURED_TRACK) or "trusted_observation_policy" in kwargs:
            raise ValueError("Task 14 observation policy is selected by the recipe")
        self.track = track
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
        ):
            raise ValueError("Task 14 requires graph protocol 4 and delta transport")
        if kwargs.pop("graph_batch", "none") != "none":
            raise ValueError("Task 14 requires individual calls")
        limit = 16 * 1024 * 1024
        if kwargs.pop("output_limit", limit) != limit or kwargs.pop(
            "graph_state_limit", None
        ) not in (None, limit):
            raise ValueError("Task 14 requires its frozen graph and output limits")
        limits = GraphLimits(message_bytes=limit, depth=128)
        if kwargs.pop("graph_limits", limits) != limits:
            raise ValueError("Task 14 requires its frozen graph bounds")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            output_limit=limit,
            graph_state_limit=limit,
            graph_limits=limits,
            trusted_observation_policy=BELL_SHOTS if track == CAPTURED_TRACK else None,
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task)

    def configuration(self, task):
        if task.digest != revised_task(task).digest:
            raise ValueError("Revise Task 14 before generation and judgment")
        payload, inner = self.inner.configuration(task)
        return payload, {
            "track": self.track,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[task.public.suite]["digest"],
            "task_digest": task.digest,
            "public_task_digest": task.public.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": REQUIREMENT,
            "calls": 1,
            "oracle": "Literal phi-plus density and trusted local Aer Sampler with 100 shots",
            "runtime_qualification": "unqualified; isolated valid/invalid controls must pass",
            "release_eligible": False,
            "inner": inner,
            "limitations": [
                "Separate public request contract delegates the original sampling procedure",
                "Graph values alone do not attest candidate-native object provenance",
                *(
                    ["Terminal verdict does not retain the trusted run's raw bitstrings"]
                    if self.track == TRACK
                    else ["Ordered shots are local evidence tied to the trusted terminal record"]
                ),
                "Isolated resources, encoder integrity and independent admission are pending",
            ],
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
