"""Protected checks for symbolic, bound and fixed Qiskit rotations."""

from graybench.graph_limits import GraphLimits
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.upstream import UpstreamJudge

ROTATION_RECIPES = {
    "qhe7-symbolic-rx-graph-v1": (7, "create_parametrized_gate", ""),
    "qhe8-bound-rx-graph-v1": (8, "rx_gate", "value=None"),
    "qhe13-u-action-graph-v1": (13, "custom_rotation_gate", ""),
    "qhe38-controlled-rotation-graph-v1": (
        38,
        "create_quantum_circuit_based_h0_crz01_h1_cry10",
        "theta",
    ),
}
OUTPUT_BYTES = 1024 * 1024
ROTATION_GRAPH_LIMITS = GraphLimits(message_bytes=OUTPUT_BYTES, depth=128)

# Pinned record and digest with its public prompt and checker omitted.
SOURCE_RECORDS = {
    (7, "normal"): (
        "c16dd184188d79513b0221daccab5557325b222ddaf909f65ab32f09cb7fe0b3",
        "c9a92fae5c4fab004f7c2464bf8c97389b3f60b6d3348cb7f4e6b3a7e44a8404",
    ),
    (7, "hard"): (
        "601bb3683b0ec65f2cd2d940c1a64e6b1e63782c982a1be6331c9405f8448c9c",
        "2bdb0fad35897431d3c2ae5f8de26a7a89e10b28f49b8806baf822a0ed744a01",
    ),
    (8, "normal"): (
        "80cdd176a54341f55c95f62cca98fb88776756ef765defd0c5442bb07820944a",
        "63da5f0ed4b9cb54b366fca49646eade8b2cecd16a20f81ddafe761a02eca5f0",
    ),
    (8, "hard"): (
        "60d52deb1a986c5382211d1f02c03737f27dc82aaa837f8cc02a8fce18869c91",
        "59f40d2edc42615334d838f37548c97f727614ef000c821d083d2ab300fdc26f",
    ),
    (13, "normal"): (
        "f1da288eebb68a91c1a8fc47dc5fb76cd104a6bfc735bfb72d0e857629810ab4",
        "7b3f8b93c00e5890ee54a80dc4f2ae56c9c06571a87bbf2da2feacf1878cbfec",
    ),
    (13, "hard"): (
        "c2333dd969da759a7f1dbcbeacdcbaea03bbe0b6a266643c88ae399b3c6033fd",
        "a17e8eee370cbec365968fdbdf0a09abc07345cbaaabdd03185ba6f4d2eb9c01",
    ),
    (38, "normal"): (
        "fcbbd01805b72e318d7ddf555b3e2354710ec67b83d88de7749d9d81dc8176c9",
        "5d99b2dd3a937911326b499e40b67baa482949ad6a495a08c40a5e656a2e05a8",
    ),
    (38, "hard"): (
        "d4159abfe3a8e8d4299cc0511ddc8689d59ba1077f10e185df1ec1464cbfc110",
        "8d9b5860271ee2323d78669cd23e5ac58968db7ae70a5e8a76aa77b136562c0e",
    ),
}
REQUIREMENTS = {
    7: (
        "Return a one-qubit circuit whose only nontrivial operation is a standard RX on "
        "qubit 0. Its angle must equal the circuit's sole unbound Qiskit parameter, "
        "named theta."
    ),
    8: (
        "Return a one-qubit circuit whose only nontrivial operation is a standard RX on "
        "qubit 0. When value is omitted or None, its angle must equal the circuit's sole "
        "unbound Qiskit parameter, named theta. Otherwise value is a finite real angle in "
        "radians, including zero and negative values. Use it as the numeric RX angle at "
        "absolute tolerance 1e-12 and return a circuit with no unbound parameters."
    ),
    13: (
        "Return a one-qubit circuit that implements U(pi/2, pi/2, pi/2) with no unbound "
        "parameters. Standard numeric one-qubit unitary gates and equivalent decompositions "
        "are allowed, including UnitaryGate with a finite unitary 2-by-2 matrix. "
        "Compare the full complex operator up to one overall phase at absolute tolerance 1e-10."
    ),
    38: (
        "Return a two-qubit circuit with no unbound parameters. Its nontrivial operations "
        "must be standard H on qubit 0, CRZ from qubit 0 to 1, H on qubit 1, and CRY from "
        "qubit 1 to 0, in that order. Each control activates on one. Both rotation angles "
        "must equal the supplied finite real theta in radians at absolute tolerance 1e-12."
    ),
}
COMMON_REQUIREMENTS = (
    " Return a plain Qiskit 2.4.2 QuantumCircuit with no classical bits. Barriers and numeric "
    "global phases are allowed and omitted from the operation sequence. Qubit indices "
    "refer to circuit order, regardless of register names. Plain Gate or Instruction "
    "wrappers with explicit circuit definitions are expanded in operand order. At most "
    "eight wrapper levels and 256 instructions including wrappers and barriers are allowed. "
    "The graph message, state and cumulative process output limits are 1 MiB. "
    f"The transport allows {ROTATION_GRAPH_LIMITS.depth} graph levels, "
    f"{ROTATION_GRAPH_LIMITS.nodes:,} nodes, {ROTATION_GRAPH_LIMITS.edges:,} edges, "
    f"and {ROTATION_GRAPH_LIMITS.array_bytes // 1024} KiB each for array and matrix storage."
)

CHECK = """def check(candidate):
    from importlib.metadata import version
    from math import isfinite, pi

    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.circuit import Barrier, Gate, Instruction
    from qiskit.circuit.library import CRYGate, CRZGate, GlobalPhaseGate, HGate, RXGate
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Operator

    from graybench.graph_control_flow import native_operation

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for rotation checking')

    task = ROTATION_TASK
    angles = (0.0, -2.125, 0.173, pi / 2, 3 * pi / 4, 2 * pi + 0.375)
    rx_signature = [(RXGate, (0,))]
    controlled_signature = [(HGate, (0,)), (CRZGate, (0, 1)), (HGate, (1,)), (CRYGate, (1, 0))]

    def numeric(value):
        try:
            assert isfinite(float(value)), 'Expected a finite numeric angle or phase'
        except (TypeError, ValueError, OverflowError) as exc:
            raise AssertionError('Expected a finite numeric angle or phase') from exc

    def collect(circuit, width):
        remaining = 256

        def expand(source, wires, depth):
            nonlocal remaining
            assert type(source) is QuantumCircuit, 'Expected a QuantumCircuit'
            data = source._data
            intrinsic = data.copy_empty_like()
            assert intrinsic.num_qubits == len(wires), 'Incorrect qubit count'
            assert intrinsic.num_clbits == 0, 'Unexpected classical bits'
            numeric(data.global_phase)
            assert depth <= 8, 'Too many composite definition levels'
            remaining -= len(data)
            assert remaining >= 0, 'Too many instructions including composite definitions'
            wire_map = dict(zip(intrinsic.qubits, wires, strict=True))
            for item in data:
                operation = native_operation(item, intrinsic)
                positions = tuple(wire_map[bit] for bit in item.qubits)
                if operation.base_class is Barrier:
                    continue
                if operation.base_class is GlobalPhaseGate:
                    numeric(operation.params[0])
                    continue
                if type(operation) in {Gate, Instruction}:
                    definition = operation.definition
                    assert definition is not None, 'Missing explicit gate definition'
                    yield from expand(definition, positions, depth + 1)
                else:
                    yield operation, positions

        operations = list(expand(circuit, tuple(range(width)), 0))
        parameters = tuple(QuantumCircuit._from_circuit_data(circuit._data).parameters)
        return operations, parameters

    def sequence(operations, expected):
        actual = [(operation.base_class, wires) for operation, wires in operations]
        assert actual == expected, 'Incorrect rotation operation sequence'

    def numeric_angle(operation, angle):
        actual = operation.params[0]
        numeric(actual)
        assert abs(float(actual) - angle) <= 1e-12, 'Incorrect numeric angle'

    def check_rx(circuit, angle=None):
        operations, parameters = collect(circuit, 1)
        sequence(operations, rx_signature)
        gate = operations[0][0]
        if angle is None:
            assert len(parameters) == 1 and parameters[0].name == 'theta', (
                'Expected one free parameter named theta'
            )
            assert gate.params[0] == parameters[0], 'RX angle must equal theta'
        else:
            assert not parameters, 'Unexpected unbound parameters'
            numeric_angle(gate, angle)

    if task == 7:
        check_rx(candidate())
    elif task == 8:
        check_rx(candidate())
        check_rx(candidate(value=None))
        for angle in angles:
            check_rx(candidate(value=angle), angle)
    elif task == 13:
        operations, parameters = collect(candidate(), 1)
        assert not parameters, 'Unexpected unbound parameters'
        actual = np.eye(2, dtype=complex)
        for operation, _ in operations:
            assert isinstance(operation, Gate), 'Expected a numeric unitary gate'
            try:
                matrix = Operator(operation).data
            except (QiskitError, TypeError, ValueError) as exc:
                raise AssertionError('Expected a numeric unitary gate') from exc
            assert (
                matrix.shape == (2, 2)
                and np.all(np.isfinite(matrix))
                and np.allclose(matrix.conj().T @ matrix, np.eye(2), atol=1e-10, rtol=0)
            ), 'Expected a numeric unitary gate'
            actual = matrix @ actual
        expected = np.array([[1, -1j], [1j, -1]]) / np.sqrt(2)
        overlap = np.vdot(expected, actual)
        assert abs(overlap) > 0, 'Incorrect complete U rotation action'
        phase = overlap / abs(overlap)
        assert np.allclose(actual, phase * expected, atol=1e-10, rtol=0), (
            'Incorrect complete U rotation action'
        )
    else:
        for angle in angles:
            operations, parameters = collect(candidate(angle), 2)
            sequence(operations, controlled_signature)
            assert not parameters, 'Unexpected unbound parameters'
            for index in (1, 3):
                gate = operations[index][0]
                assert gate.ctrl_state == 1, 'Incorrect closed control state'
                numeric_angle(gate, angle)
"""


def revised_task(task, recipe):
    number, entry, signature = ROTATION_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    requirement = REQUIREMENTS[number] + COMMON_REQUIREMENTS
    if suite == "normal":
        imports = "from qiskit import QuantumCircuit\n"
        if number in (7, 8):
            imports += "from qiskit.circuit import Parameter\n"
        elif number == 13:
            imports += "import numpy as np\n"
        prompt = imports + f"def {entry}({signature}):\n" + f'    """{requirement}"""\n'
    else:
        prompt = requirement + f" Implement {entry}({signature}) in Python."
    checker = CHECK.replace("ROTATION_TASK", str(number))
    if task.digest == pinned:
        return task.model_copy(
            update={
                "public": task.public.model_copy(update={"prompt": prompt}),
                "upstream_test": checker,
            }
        )
    context = task.model_dump(mode="json")
    del context["public"]["prompt"]
    del context["upstream_test"]
    if (
        task.public.prompt == prompt
        and task.upstream_test == checker
        and identity(context) == context_digest
    ):
        return task
    raise ValueError("Expected the exact pinned task or its exact protected rotation revision")


class RotationJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("trusted_observation_policy", None) is not None
        ):
            raise ValueError("Rotation checking requires individual delta graph calls")
        if (
            kwargs.pop("output_limit", OUTPUT_BYTES) != OUTPUT_BYTES
            or kwargs.pop("graph_limits", ROTATION_GRAPH_LIMITS) != ROTATION_GRAPH_LIMITS
            or kwargs.pop("graph_state_limit", None) not in (None, OUTPUT_BYTES)
        ):
            raise ValueError("Rotation checking requires its frozen graph limits")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            output_limit=OUTPUT_BYTES,
            graph_limits=ROTATION_GRAPH_LIMITS,
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.recipe)

    def configuration(self, task):
        if self.revise(task) != task:
            raise ValueError("Revise the rotation task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        number, _, _ = ROTATION_RECIPES[self.recipe]
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": REQUIREMENTS[number] + COMMON_REQUIREMENTS,
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
