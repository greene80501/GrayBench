"""Protected value checks for fixed states, operators and a variable-width state family."""

from graybench.graph_limits import GraphLimits
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.rotation_revisions import OUTPUT_BYTES, ROTATION_GRAPH_LIMITS
from graybench.task6_revision import CHECK as BASIS_SOURCE
from graybench.task6_revision import OUTPUT_BYTES as BASIS_OUTPUT_BYTES
from graybench.upstream import UpstreamJudge

BASIS_RECIPE = "qhe5-basis-index-one-graph-v1"
QUANTUM_OUTPUT_RECIPES = {
    BASIS_RECIPE: (5, "create_state_prep", ""),
    "qhe39-uniform-statevector-values-v1": (39, "create_uniform_superposition", "n: int"),
    "qhe42-pauli-combination-values-v1": (42, "combine_op", ""),
    "qhe83-bell-density-concurrence-values-v1": (83, "calculate_bell_state_properties", ""),
    "qhe92-bell-stabilizer-values-v1": (92, "calculate_stabilizer_state_info", ""),
    "qhe105-dihedral-action-values-v1": (105, "initialize_cnot_dihedral", ""),
    "qhe106-composed-dihedral-action-values-v1": (106, "compose_cnot_dihedral", ""),
    "qhe107-scalar-composition-values-v1": (107, "compose_scalar_ops", ""),
}
SOURCE_RECORDS = {
    (5, "normal"): (
        "adba81c3970de0d54eeec9521bba96b721862b63618f120cf552f6f8b76646f0",
        "07350f3f7bd845e5a4a2e9acb56ba4d4a6a42ec037c7edf9055c2fdf9ffa82da",
    ),
    (5, "hard"): (
        "529112872b93b8c106cd2b95bccb996eb614df1d740f2499d78818efde7f3415",
        "ce968088fc2970463bb935487ece27f79cba6a817063c0055e029902ac285f55",
    ),
    (39, "normal"): (
        "362389e84143820a5b9f06ddec3a17b561409eecd43b20c2357541489c724f9a",
        "aec1d15c7656989b42c376d32627fe9a31d90f7727167955c618705d7decaa51",
    ),
    (39, "hard"): (
        "58be524163a4971f2f39559f2c6899e53a18967e00fd8443ba39e0f658947e29",
        "c86fa17514ec2e501e123d8c3f6b561a25dd0a7deb932e1de0795a50212c9c10",
    ),
    (42, "normal"): (
        "263b468cd444b9d056a81daeae47fa4728f871b5a4087348da2a8cb5521f1fe8",
        "7255d5ce6f8f97c1f8afba4c8b4bae0c94fbf13503711cc96f6a58b0b0b8b6e9",
    ),
    (42, "hard"): (
        "e6f70f9985cc49ff03379c22da6d78811f4ee5b29d6b27b30211740767a1cf2f",
        "529b2a845217e5e394620180de38d6be11538fdd0750f1050da60c08392d24fb",
    ),
    (83, "normal"): (
        "0f536ddcbd7991655ccad5dd731bc2dd90f9e96d44551b5f4721531e6d49d9a5",
        "bbb07b4ae682280ede9d9501cc51d4c09efc5592f7a11dd1c97a2c3ba3cbd41b",
    ),
    (83, "hard"): (
        "1eeba5d2a8104ac217c1d2a9ccbc7bba1e3705d4a7493f884250a575ff1efc32",
        "c00bfadfb23f866514498fb24f89a6495c615dbff985558a88b7d52865177b37",
    ),
    (92, "normal"): (
        "a2f5faa302f2d3ba7c03c9bde7e2449004ea53793d25f2b61c28a4f028cabb29",
        "e5a7866ec078acbbfe96583b6254ade41026fe500eda0b87cce8f7d6b4406dbc",
    ),
    (92, "hard"): (
        "477581c901dd58382c4b0bd8bed36c57a83d24b423dde76fc5bc4c89ec156547",
        "76887defaf6e34e365a40f1c0986f2d9c4d3377e48511560ac28c8f8b6b388d8",
    ),
    (105, "normal"): (
        "3b712345da586608d7983bbed283e38a332a77912ba4c75e6134ebc4cb91fcc1",
        "16df86f627acb1f5d0e7e90cad04f88c42d666df84aed3073a2ad44412690827",
    ),
    (105, "hard"): (
        "6fb118379baeddba5a9758f1692aadc1160afad26cc82bb958d3800af1ba8c02",
        "03e08720f47bd25dde6fab9d5c25b5518966e4dffef26692f8e66a69556f8aa2",
    ),
    (106, "normal"): (
        "01b51fde0f6c4f5e7cbb52442ed5eaed5db91773f8fd2e5a2251d4bc2342f333",
        "b4f18fa7d0aef2feca4857b2a391fb64bcc7accb8b1291772e9b883e1557f3e7",
    ),
    (106, "hard"): (
        "5099d47e7c47092660af8b7a7edf34aba9dafeae49cc639ce377feada1ef0b51",
        "e9a5a6dda4a307e18fdfb73a6d6b49ae9c1b1c697b13bc55b35c2403ecb73cfc",
    ),
    (107, "normal"): (
        "6521f977576bc5c9c198f5e77953c05689d5ccfccb8c6e2b35cf102e5b26585b",
        "17a5a8a07d3beb7aa0ee1d7342bf3d748b17d2879ce184bcfe51650fef1bab67",
    ),
    (107, "hard"): (
        "fee66152b668583f8adc33ca0309852a305146d3610f024640fa38a6f3fd6f11",
        "fccb8a349089e432a3e4a6b2532fe1142da0d62932b0eee9aaa6461d0c6f9794",
    ),
}
REQUIREMENTS = {
    5: (
        "Return a plain Qiskit QuantumCircuit on one to six qubits with no classical bits "
        "or unbound parameters. From the all-zero input it must prepare the computational "
        "basis state of index 1, with qubit 0 set to one and all other qubits zero. The judge "
        "uses deterministic density evolution and compares every entry at absolute tolerance "
        "1e-10. Use graph-supported numeric unitaries, barriers, resets, Initialize, or "
        "numeric trace-preserving Kraus operations. Explicit Gate, ControlledGate and "
        "Instruction definitions may be expanded through 16 levels, with at most 1024 "
        "combined instruction entries and Kraus matrices visited. Gate definitions may "
        "contain only unitaries and barriers. The same tolerance checks unitarity and trace "
        "preservation. The graph message, state and process output limits are 16 MiB."
    ),
    39: (
        "For an integer n from 1 to 8 inclusive, return a Qiskit Statevector with n "
        "two-dimensional subsystems and a normalized uniform superposition with equal "
        "complex amplitudes in the computational basis. The norm and every amplitude "
        "are compared at absolute tolerance 1e-10, allowing a single overall phase."
    ),
    42: (
        "Return a two-qubit Qiskit Operator equal to 0.5 times (XX + YY - 3 ZZ). "
        "Use two input and two output qubit dimensions. Compare all complex matrix "
        "entries in Qiskit computational basis order at absolute tolerance 1e-10. "
        "The overall sign and phase are part of this operator. Its placement metadata "
        "is outside the score."
    ),
    83: (
        "Return a tuple of length two containing the two-qubit phi-plus Bell state's "
        "density matrix followed by its concurrence. The density matrix may be a Qiskit "
        "DensityMatrix with two qubit dimensions or a finite numeric 4-by-4 array, "
        "including nested lists or tuples. Compare all complex entries in computational "
        "basis order at absolute tolerance 1e-10. Compare the real concurrence at absolute "
        "tolerance 1e-7."
    ),
    92: (
        "Return a tuple of a two-qubit Qiskit StabilizerState for the phi-plus Bell state "
        "and a dict of its computational-basis probabilities. Equivalent stabilizer "
        "representations are accepted. Use two-character binary string keys with qubit 1 "
        "on the left. Zero-probability keys may be explicit or omitted. Probabilities "
        "must be finite and nonnegative, with absolute tolerance 1e-10 for each value "
        "and for their total. The StabilizerState must use default RNG state without a "
        "bound subsystem selection."
    ),
    105: (
        "Return a two-qubit Qiskit CNOTDihedral element for CX with qubit 0 controlling "
        "qubit 1 followed by T on qubit 0. The affine basis map and relative phases "
        "must match on every computational-basis input. A common phase is allowed. "
        "Return the element without a bound subsystem selection."
    ),
    106: (
        "Return a two-qubit Qiskit CNOTDihedral element representing the composition of "
        "two circuits. The first circuit applies CX from qubit 0 to 1 then T on qubit 0. "
        "The second applies the same operations and then X on qubit 1. Apply the first "
        "circuit and then the second. The affine basis map and relative phases must "
        "match on every computational-basis input. A common phase is allowed. "
        "Return the element without a bound subsystem selection."
    ),
    107: (
        "Return a Qiskit ScalarOp representing the composition of two dimension-two "
        "scalar identity operators each with coefficient 2. Its single input and output "
        "subsystems must each have dimension 2. The scalar coefficient is compared exactly."
    ),
}
QUANTUM_CIRCUIT_IMPORT = "from qiskit import QuantumCircuit\n"
NORMAL_IMPORTS = {
    5: QUANTUM_CIRCUIT_IMPORT,
    39: QUANTUM_CIRCUIT_IMPORT + "from qiskit.quantum_info import Statevector\n",
    42: "from qiskit.quantum_info.operators import Operator, Pauli\n",
    83: QUANTUM_CIRCUIT_IMPORT + "from qiskit.quantum_info import DensityMatrix, concurrence\n",
    92: QUANTUM_CIRCUIT_IMPORT + "from qiskit.quantum_info import StabilizerState\n",
    105: QUANTUM_CIRCUIT_IMPORT + "from qiskit.quantum_info import CNOTDihedral\n",
    106: QUANTUM_CIRCUIT_IMPORT + "from qiskit.quantum_info import CNOTDihedral\n",
    107: "from qiskit.quantum_info import ScalarOp\n",
}
NORMAL_RETURNS = {
    39: "Statevector",
    42: "Operator",
    105: "CNOTDihedral",
    106: "CNOTDihedral",
    107: "ScalarOp",
}


def requirements(number):
    if number != 5:
        return (
            REQUIREMENTS[number]
            + " Use the registered Qiskit 2.4.2 logical value representation. Array storage "
            "layout is outside the score. "
            "Numeric arrays are limited to 512 KiB per array. The process output limit is 1 MiB."
        )
    limits = ROTATION_GRAPH_LIMITS
    contract = REQUIREMENTS[number] + " Use the registered Qiskit 2.4.2 graph representations."
    return (
        contract + f" The graph allows {limits.depth} levels, {limits.nodes:,} nodes, "
        f"{limits.edges:,} edges and {limits.array_bytes // 1024} KiB each for arrays and matrices."
    )


BASIS_CHECK = (
    BASIS_SOURCE.split("\n\ndef check(candidate):", 1)[0]
    + """


def check(candidate):
    from importlib.metadata import version

    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.exceptions import QiskitError

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for basis checking')
    circuit = candidate()
    assert type(circuit) is QuantumCircuit, 'Expected a QuantumCircuit'
    width = circuit.num_qubits
    assert 1 <= width <= 6, 'Invalid basis preparation width'
    try:
        actual = prepared_density(circuit)
    except QiskitError as error:
        raise AssertionError('Invalid instruction for deterministic preparation') from error
    target = np.zeros((2**width, 2**width), dtype=complex)
    target[1, 1] = 1
    assert actual.shape == target.shape and np.isfinite(actual).all(), 'Invalid density matrix'
    assert np.allclose(actual, target, atol=1e-10, rtol=0), 'Incorrect prepared basis state'
"""
)

VALUE_CHECK = """def check(candidate):
    from importlib.metadata import version

    import numpy as np
    from qiskit.quantum_info import CNOTDihedral, DensityMatrix, Operator
    from qiskit.quantum_info import ScalarOp, StabilizerState, Statevector

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for value checking')

    task = OUTPUT_TASK
    tolerance = 1e-10

    def array(value, shape, message, kinds='iufc'):
        try:
            actual = np.asarray(value)
        except (TypeError, ValueError, OverflowError) as error:
            raise AssertionError(message) from error
        assert actual.shape == shape and actual.dtype.kind in kinds, message
        assert np.isfinite(actual).all(), message
        return actual

    def vector():
        for width in range(1, 9):
            actual = candidate(width)
            assert type(actual) is Statevector, 'Expected a Statevector'
            assert actual.dims() == (2,) * width, 'Incorrect Statevector dimensions'
            size = 1 << width
            data = array(actual.data, (size,), 'Invalid amplitudes')
            assert abs(np.linalg.norm(data) - 1) <= tolerance, 'Expected a normalized Statevector'
            target = np.full(size, 1 / np.sqrt(size), dtype=complex)
            overlap = np.vdot(target, data)
            assert abs(overlap) > 0, 'Incorrect uniform amplitudes'
            assert np.allclose(data, overlap / abs(overlap) * target, atol=tolerance, rtol=0), (
                'Incorrect uniform amplitudes'
            )

    def dihedral(actual):
        assert type(actual) is CNOTDihedral, 'Expected a CNOTDihedral'
        assert actual.num_qubits == 2, 'Incorrect CNOTDihedral dimensions'
        linear = array(actual.linear, (2, 2), 'Invalid affine matrix', 'biu')
        shift = array(actual.shift, (2,), 'Invalid affine shift', 'biu')
        assert np.isin(linear, (0, 1)).all() and np.isin(shift, (0, 1)).all(), 'Invalid affine map'

        polynomial = actual.poly
        constant = array(polynomial.weight_0, (), 'Invalid phase constant', 'iu')
        first = array(polynomial.weight_1, (2,), 'Invalid phase weights', 'iu')
        second = array(polynomial.weight_2, (1,), 'Invalid phase weights', 'iu')
        array(polynomial.weight_3, (0,), 'Invalid phase weights', 'iu')
        assert 0 <= constant <= 7 and np.all((0 <= first) & (first <= 7)), 'Invalid phase weights'
        assert 0 <= second[0] <= 7, 'Invalid phase weights'
        for low in (0, 1):
            for high in (0, 1):
                bits = np.array([low, high], dtype=int)
                expected = (low, high ^ low) if task == 105 else (low, high ^ 1)
                assert tuple((linear.astype(int) @ bits + shift.astype(int)) % 2) == expected, (
                    'Incorrect affine basis action'
                )
                relative = (first.astype(int) @ bits + int(second[0]) * low * high) % 8
                assert relative == low * (1 if task == 105 else 2), 'Incorrect relative phase'

    if task == 39:
        vector()
        return

    actual = candidate()
    if task == 42:
        assert type(actual) is Operator, 'Expected an Operator matrix'
        assert actual.input_dims() == actual.output_dims() == (2, 2), (
            'Incorrect operator dimensions'
        )
        x = np.array([[0, 1], [1, 0]])
        y = np.array([[0, -1j], [1j, 0]])
        z = np.diag([1, -1])
        expected = (np.kron(x, x) + np.kron(y, y) - 3 * np.kron(z, z)) / 2
        data = array(actual.data, (4, 4), 'Invalid operator matrix')
        assert np.allclose(data, expected, atol=tolerance, rtol=0), 'Incorrect operator matrix'
    elif task == 83:
        assert type(actual) is tuple and len(actual) == 2, 'Expected a density matrix tuple'
        rho, concurrence = actual
        if type(rho) is DensityMatrix:
            assert rho.dims() == (2, 2), 'Incorrect density matrix dimensions'
            rho = rho.data
        else:
            assert type(rho) in (list, tuple, np.ndarray), 'Expected a numeric density matrix'
        state = np.array([1, 0, 0, 1], dtype=complex)
        expected = np.outer(state, state.conj()) / 2
        data = array(rho, (4, 4), 'Invalid density matrix')
        assert np.allclose(data, expected, atol=tolerance, rtol=0), 'Incorrect density matrix'
        scalar = array(concurrence, (), 'Invalid concurrence', 'iuf')
        assert abs(float(scalar) - 1) <= 1e-7, 'Incorrect concurrence'
    elif task == 92:
        assert type(actual) is tuple and len(actual) == 2, 'Expected a stabilizer tuple'
        state, probabilities = actual
        assert type(state) is StabilizerState, 'Expected a stabilizer state'
        assert state.num_qubits == 2 and state.is_valid(), 'Invalid stabilizer state'
        reference = StabilizerState.from_stabilizer_list(['+XX', '+ZZ'])
        assert state.equiv(reference), 'Incorrect Bell stabilizer state'
        expected = {'00': .5, '01': 0., '10': 0., '11': .5}
        assert type(probabilities) is dict and probabilities.keys() <= expected.keys(), (
            'Invalid probabilities dictionary'
        )
        total = 0.
        for label, wanted in expected.items():
            got = float(array(probabilities.get(label, 0.), (), 'Invalid probabilities', 'iuf'))
            assert got >= 0 and abs(got - wanted) <= tolerance, 'Incorrect Bell probabilities'
            total += got
        assert abs(total - 1) <= tolerance, 'Incorrect total probability'
    elif task in (105, 106):
        dihedral(actual)
    else:
        assert type(actual) is ScalarOp, 'Expected a ScalarOp'
        assert actual.input_dims() == actual.output_dims() == (2,), 'Incorrect scalar dimensions'
        coeff = array(actual.coeff, (), 'Invalid scalar coefficient')
        assert coeff == 4, 'Incorrect scalar coefficient'
"""


def revised_task(task, recipe):
    number, entry, arguments = QUANTUM_OUTPUT_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    contract = requirements(number)
    if suite == "normal":
        return_type = NORMAL_RETURNS.get(number)
        annotation = f" -> {return_type}" if return_type is not None else ""
        prompt = (
            NORMAL_IMPORTS[number]
            + f"def {entry}({arguments}){annotation}:\n"
            + f'    """{contract}"""\n'
        )
    else:
        prompt = contract + f" Implement {entry}({'n' if number == 39 else ''}) in Python."
    checker = BASIS_CHECK if number == 5 else VALUE_CHECK.replace("OUTPUT_TASK", str(number))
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
    raise ValueError("Expected the exact pinned task or its exact quantum output revision")


class QuantumOutputJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        if recipe != BASIS_RECIPE:
            if (
                kwargs.pop("protocol", 3) != 3
                or kwargs.pop("graph_transport", "snapshot-v1") != "snapshot-v1"
                or kwargs.pop("graph_batch", "none") != "none"
                or kwargs.pop("graph_limits", None) is not None
                or kwargs.pop("graph_state_limit", None) is not None
                or kwargs.pop("trusted_observation_policy", None) is not None
                or kwargs.pop("output_limit", OUTPUT_BYTES) != OUTPUT_BYTES
            ):
                raise ValueError(
                    "Quantum output checking requires its frozen logical value transport"
                )
            self.inner = UpstreamJudge(protocol=3, output_limit=OUTPUT_BYTES, **kwargs)
            return
        output = BASIS_OUTPUT_BYTES
        limits = GraphLimits(message_bytes=output, depth=ROTATION_GRAPH_LIMITS.depth)
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", output) != output
            or kwargs.pop("graph_limits", limits) != limits
            or kwargs.pop("graph_state_limit", None) not in (None, output)
        ):
            raise ValueError("Quantum output checking requires its frozen delta graph limits")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            output_limit=output,
            graph_limits=limits,
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.recipe)

    def configuration(self, task):
        if self.revise(task) != task:
            raise ValueError("Revise the quantum output task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        number, _, _ = QUANTUM_OUTPUT_RECIPES[self.recipe]
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": requirements(number),
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
