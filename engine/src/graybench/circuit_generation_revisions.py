"""Protected, reproducible Qiskit circuit generation conditions."""

from textwrap import indent

from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.rotation_revisions import OUTPUT_BYTES, ROTATION_GRAPH_LIMITS
from graybench.upstream import UpstreamJudge

GENERATION_RECIPES = {
    "qhe45-seeded-clifford-tableau-graph-v1": (45, "get_random_clifford", "n_qubits, seed"),
    "qhe46-seeded-linear-map-graph-v1": (46, "get_random_linear_function", "n_qubits, seed"),
    "qhe93-seeded-clifford-action-graph-v1": (93, "synthesize_clifford_circuit", "n_qubits"),
    "qhe127-measured-seeded-circuit-graph-v1": (127, "random_circuit_depth", "seed=17"),
}
SOURCE_RECORDS = {
    (45, "normal"): (
        "d1f4af88f132c1037593ed64485d7b27e9a1ce7e9a5fc00b909836401a1a7b34",
        "2e40cc085b945381f11798f36d4d7b19937339dffde17f1bfda3f6effd3b635c",
    ),
    (46, "normal"): (
        "f7211254ebd9944c1e5f424a5f32edb59245695392944ba55e9ae3772eb8a5f3",
        "299cf5299d03ebe70a2013d91e2581c1e973065988c3dd841b572615c4740d94",
    ),
    (93, "normal"): (
        "9df0f4772e3f866d54752627576c27c6b798859ae5d72a94fb7463804408c96a",
        "89ad24da0094451e56e09924c0595153d6ea414cb3406b1c7e7a6d515a5e80af",
    ),
    (127, "normal"): (
        "2ab1cbbffbc23de6c21a31a8e598265f57ae0051f80f72c8ccb90302bbc1631d",
        "94c1e1e54388afb60d371ec597b1930de804ccb418aabb67b4f8d897bfae9278",
    ),
    (45, "hard"): (
        "fafe876f8a9e0df7bdc4d06c795e2b11410d8456427aa3fd080e2f5846cd5c8c",
        "c97ebbaca8c21945998264f29163d9da903ffa5b06ba0445ff3d84196c59ac2f",
    ),
    (46, "hard"): (
        "0047df9eb0050723f01577ce7d020316636a4e926fd169598e336204018908a2",
        "faa9428efa4bd1797c9a92464f31e94718a2dbd1fbe8d73ce1fc014072091260",
    ),
    (93, "hard"): (
        "836358b0f6c7aed0e35d2fdaa3090dc7a48b7ec2c57a621f4da1cfcf9afa896a",
        "8094b097afeef37d2e954b15342b505d2e225a5f31431e91d470d30116d01ec6",
    ),
    (127, "hard"): (
        "095f1448ba7797ed58935af3af40aeeed7854cead80704b0f2aca92153eed1db",
        "17a16c738766215d36a81641ef90c3e970e37f89e99c26ccd1b55c11dc8ef304",
    ),
}
SEED_RANGE = "The supplied seed is a Python integer from 0 through 4294967295."
CONTRACTS = {
    45: (
        "Given a Python integer n_qubits from 1 through 6 and a seed, return the Qiskit "
        "Clifford object for random_clifford(n_qubits, seed=seed). The entire signed "
        "boolean tableau must match. " + SEED_RANGE
    ),
    46: (
        "Given a Python integer n_qubits from 1 through 6 and a seed, return a Qiskit "
        "LinearFunction whose binary matrix is random_invertible_binary_matrix"
        "(n_qubits, seed=seed). Its circuit definition must implement the same linear "
        "map, including relative phase, on the full computational basis. " + SEED_RANGE
    ),
    93: (
        "Given a Python integer n_qubits from 1 through 6, synthesize the Clifford "
        "from random_clifford(n_qubits, seed=1234) into a QuantumCircuit with no "
        "classical bits. Any synthesis with the same full operator is accepted."
    ),
    127: (
        "Return the four-qubit, depth-three Qiskit random_circuit with the supplied "
        "seed, defaulting to 17 when omitted. Keep the generated top-level gate "
        "classes, parameters, ordered operands and order on each wire. With four classical bits, "
        "measure qubit i into classical bit i exactly once after all gates. "
        "Measurement order, register names and optional barriers are ignored. " + SEED_RANGE
    ),
}
COMMON_CONTRACT = (
    " Use graph-supported Qiskit 2.4.2 values with finite numeric gates and no unbound "
    "parameters. Circuit measurements are allowed only as stated. The judge checks "
    "at most 256 instructions, including barriers and expanded wrappers. When computing "
    "an operator it expands gates without a direct matrix to depth eight. "
    "Register-backed bits are supported. "
    "Numeric comparisons allow absolute error 1e-10 with zero relative tolerance. "
    "Operator comparisons ignore one overall global phase. The graph message, expanded "
    "state and cumulative process output limits are 1 MiB. "
    f"The graph allows {ROTATION_GRAPH_LIMITS.depth} levels, "
    f"{ROTATION_GRAPH_LIMITS.nodes:,} nodes, {ROTATION_GRAPH_LIMITS.edges:,} edges, "
    f"and {ROTATION_GRAPH_LIMITS.array_bytes // 1024} KiB each for array and matrix storage."
)
REFERENCES = {
    45: (
        "from qiskit.quantum_info import random_clifford",
        "return random_clifford(n_qubits, seed=seed)",
    ),
    46: (
        "from qiskit.circuit.library import LinearFunction\n"
        "from qiskit.synthesis.linear import random_invertible_binary_matrix",
        "return LinearFunction(random_invertible_binary_matrix(n_qubits, seed=seed))",
    ),
    93: (
        "from qiskit.quantum_info import random_clifford\n"
        "from qiskit.synthesis import synth_clifford_full",
        "return synth_clifford_full(random_clifford(n_qubits, seed=1234))",
    ),
    127: (
        "from qiskit.circuit.random import random_circuit",
        "return random_circuit(4, 3, measure=True, seed=seed)",
    ),
}
SEEDS = (17, 0, 18, 1234, 4294967295)
SEEDED_WIDTHS = ((3, 17), (3, 0), (1, 18), (6, 1234), (2, 4294967295), (4, 17), (5, 18))
CHECK = """def check(candidate):
    from importlib.metadata import version

    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.circuit import Barrier, Gate, Instruction, Measure
    from qiskit.circuit.library import GlobalPhaseGate, LinearFunction
    from qiskit.circuit.random import random_circuit
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Clifford, Operator, random_clifford
    from qiskit.synthesis.linear import random_invertible_binary_matrix

    from graybench.graph_control_flow import native_operation

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for seeded circuit generation')
    task, seeds, seeded_widths = CIRCUIT_GENERATION_SPEC

    def close(actual, expected):
        return np.allclose(actual, expected, atol=1e-10, rtol=0)

    def circuit_data(circuit, width, clbits=0):
        assert isinstance(circuit, QuantumCircuit), 'Expected a QuantumCircuit'
        data = circuit._data
        assert data.num_qubits == width and data.num_clbits == clbits, 'Incorrect circuit width'
        assert len(data) <= 256, 'Too many circuit instructions'
        intrinsic = QuantumCircuit._from_circuit_data(data)
        assert not intrinsic.num_parameters, 'Unbound parameters'
        assert np.isfinite(float(data.global_phase)), 'Invalid global phase'
        return data

    def operator(circuit, width):
        remaining = 256

        def gates(body, wires, depth=0):
            nonlocal remaining
            assert depth <= 8, 'Circuit definitions exceed the depth limit'
            data = circuit_data(body, len(wires))
            remaining -= len(data)
            assert remaining >= 0, 'Too many expanded circuit instructions'
            intrinsic = data.copy_empty_like()
            positions = dict(zip(intrinsic.qubits, wires, strict=True))
            for item in data:
                operation = native_operation(item, intrinsic)
                if operation.base_class is Barrier:
                    continue
                if operation.base_class is GlobalPhaseGate:
                    assert np.isfinite(float(item.params[0])), 'Invalid global phase'
                    continue
                assert not item.clbits and (
                    isinstance(operation, Gate) or type(operation) is Instruction
                ), 'Expected a numeric unitary gate'
                operands = tuple(positions[bit] for bit in item.qubits)
                try:
                    matrix = item.matrix
                except (QiskitError, TypeError, ValueError, OverflowError) as exc:
                    raise AssertionError('Invalid numeric gate') from exc
                if matrix is None:
                    definition = operation.definition
                    assert isinstance(definition, QuantumCircuit), (
                        'Expected a numeric unitary gate or an explicit definition'
                    )
                    yield from gates(definition, operands, depth + 1)
                    continue
                size = 1 << len(operands)
                assert (
                    matrix.shape == (size, size)
                    and np.isfinite(matrix).all()
                    and close(matrix.conj().T @ matrix, np.eye(size))
                ), 'Expected a finite unitary gate'
                yield matrix, operands

        actual = Operator(np.eye(1 << width))
        for matrix, operands in gates(circuit, range(width)):
            actual = actual.compose(Operator(matrix), qargs=operands)
        return actual.data

    def linear_operator(matrix, width):
        columns = np.arange(1 << width)
        shifts = np.arange(width)
        bits = (columns[None, :] >> shifts[:, None]) & 1
        rows = (1 << shifts) @ ((matrix @ bits) % 2)
        action = np.zeros((1 << width, 1 << width))
        action[rows, columns] = 1
        return action

    def same_action(actual, expected):
        overlap = np.vdot(expected, actual)
        return abs(overlap) > 0 and close(actual, expected * (overlap / abs(overlap)))

    def measured_parts(circuit):
        data = circuit_data(circuit, 4, 4)
        intrinsic = data.copy_empty_like()
        qi = {bit: index for index, bit in enumerate(intrinsic.qubits)}
        ci = {bit: index for index, bit in enumerate(intrinsic.clbits)}
        gates, measurements = [], []
        for item in data:
            op = native_operation(item, intrinsic)
            if op.base_class is Barrier:
                continue
            qubits = tuple(qi[bit] for bit in item.qubits)
            if op.base_class is Measure:
                measurements.append((qubits, tuple(ci[bit] for bit in item.clbits)))
                continue
            assert not measurements and not item.clbits, 'Gates must precede measurements'
            gates.append((op.base_class, qubits, tuple(item.params), item))
        assert sorted(measurements) == [((i,), (i,)) for i in range(4)], (
            'Incorrect terminal measurements'
        )
        return gates

    def compare_gate_sequence(actual, expected):
        assert len(actual) == len(expected), 'Incorrect seeded gate sequence length'
        for wire in range(4):
            given_order = [gate for gate in actual if wire in gate[1]]
            wanted_order = [gate for gate in expected if wire in gate[1]]
            assert len(given_order) == len(wanted_order), 'Incorrect seeded gate sequence length'
            for given, wanted in zip(given_order, wanted_order, strict=True):
                assert given[:2] == wanted[:2], 'Incorrect seeded gate sequence'
                params, reference = given[2], wanted[2]
                assert len(params) == len(reference) and close(params, reference), (
                    'Incorrect seeded gate parameters'
                )
                try:
                    matrix, expected_matrix = given[3].matrix, wanted[3].matrix
                except (QiskitError, TypeError, ValueError) as exc:
                    raise AssertionError('Invalid seeded gate matrix') from exc
                assert matrix is not None and matrix.shape == expected_matrix.shape and (
                    close(matrix, expected_matrix)
                ), 'Incorrect seeded gate matrix'

    def seeded_call(width, seed):
        if width == 5:
            return candidate(n_qubits=width, seed=seed)
        return candidate(width, seed)

    if task == 45:
        for width, seed in seeded_widths:
            expected = random_clifford(width, seed=seed).tableau
            result = seeded_call(width, seed)
            assert type(result) is Clifford and result.num_qubits == width, (
                'Expected a Clifford of the requested width'
            )
            assert np.array_equal(result.tableau, expected), 'Incorrect seeded Clifford tableau'
    elif task == 46:
        for width, seed in seeded_widths:
            expected = random_invertible_binary_matrix(width, seed=seed)
            expected_action = linear_operator(expected, width)
            result = seeded_call(width, seed)
            assert type(result) is LinearFunction and result.num_qubits == width, (
                'Expected a LinearFunction of the requested width'
            )
            matrix = result.linear
            assert type(matrix) is np.ndarray and matrix.dtype == bool, (
                'Expected a boolean binary map'
            )
            assert np.array_equal(matrix, expected), 'Incorrect seeded binary map'
            assert same_action(operator(result.definition, width), expected_action), (
                'Incorrect implemented linear map'
            )
    elif task == 93:
        for width in (6, 1, 3, 2, 5, 4):
            expected = random_clifford(width, seed=1234).to_operator().data
            circuit = candidate(n_qubits=width) if width == 4 else candidate(width)
            assert same_action(operator(circuit, width), expected), (
                'Incorrect synthesized Clifford action'
            )
    else:
        trials = ((17, (), {}), *((seed, (seed,), {}) for seed in seeds[:-1]),
                  (seeds[-1], (), {'seed': seeds[-1]}))
        for seed, args, kwargs in trials:
            expected = measured_parts(random_circuit(4, 3, measure=True, seed=seed))
            actual = measured_parts(candidate(*args, **kwargs))
            compare_gate_sequence(actual, expected)
"""


def revised_task(task, recipe):
    number, entry, arguments = GENERATION_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    imports, body = REFERENCES[number]
    prefix = f"{imports}\ndef {entry}({arguments}):\n"
    contract = CONTRACTS[number] + COMMON_CONTRACT
    reference = indent(body + "\n", "    ")
    if suite == "normal":
        prompt = prefix + f'    """{contract}"""\n'
    else:
        prompt = contract + f" Implement {entry}({arguments}) in Python."
        reference = prefix + reference
    checker = CHECK.replace("CIRCUIT_GENERATION_SPEC", repr((number, SEEDS, SEEDED_WIDTHS)))
    if task.digest == pinned:
        return task.model_copy(
            update={
                "public": task.public.model_copy(update={"prompt": prompt}),
                "canonical_solution": reference,
                "upstream_test": checker,
            }
        )
    context = task.model_dump(mode="json")
    del context["public"]["prompt"], context["canonical_solution"], context["upstream_test"]
    if (
        task.public.prompt == prompt
        and task.canonical_solution == reference
        and task.upstream_test == checker
        and identity(context) == context_digest
    ):
        return task
    raise ValueError("Expected the exact pinned circuit generation task or its exact revision")


class CircuitGenerationJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        self.number, _, _ = GENERATION_RECIPES[recipe]
        limits = ROTATION_GRAPH_LIMITS
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", limits) != limits
            or kwargs.pop("graph_state_limit", None) not in (None, OUTPUT_BYTES)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", OUTPUT_BYTES) != OUTPUT_BYTES
        ):
            raise ValueError("Circuit generation checks require their frozen graph limits")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            graph_limits=limits,
            output_limit=OUTPUT_BYTES,
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.recipe)

    def configuration(self, task):
        if self.revise(task) != task:
            raise ValueError("Revise the circuit generation task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[self.number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": CONTRACTS[self.number] + COMMON_CONTRACT,
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
