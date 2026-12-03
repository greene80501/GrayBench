"""Protected checks for circuit action, gate bases and controlled placement."""

from textwrap import indent

from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.rotation_revisions import OUTPUT_BYTES, ROTATION_GRAPH_LIMITS
from graybench.upstream import UpstreamJudge

CONTROLLED_BASIS_RECIPES = {
    "qhe10-xx-level-one-basis-graph-v1": (10, "create_operator"),
    "qhe17-exact-unrolled-basis-graph-v1": (17, "unroll_circuit"),
    "qhe84-controlled-unitary-action-graph-v1": (84, "controlled_custom_unitary_circuit"),
    "qhe89-two-control-h-action-graph-v1": (89, "create_controlled_hgate"),
    "qhe90-disjoint-control-composite-graph-v1": (90, "create_custom_controlled"),
    "qhe118-c3sx-placement-action-graph-v1": (118, "create_c3sx_circuit"),
}
SOURCE_RECORDS = {
    (10, "normal"): (
        "e0bf92daf0de6eb63c1dbdeb590c3be6ca044448e57a6928be4cfc14b79ef6a3",
        "fd292e2219caca667a88c88ba743cad7fe5f33e7f7cbda64e4aea9dcd7b1e35a",
    ),
    (17, "normal"): (
        "91fbb42ebec17c8d5344858915000ad66ecf34dc83a7b956b619e5a3d69a5fd0",
        "ab85ba4c320cac1acafd6e4c133270ae9984e97cc718ba774ff9d7ca9dd38daa",
    ),
    (84, "normal"): (
        "c949fbdd83dab35a6a9d1ce7f26614797f48480030481f9a0e6a8d0bbefa01a6",
        "23738e6201291f378a5bea3ebf86012e8673df7013b9831dc1926f0d97a74362",
    ),
    (89, "normal"): (
        "277f98dfeca291321d2ba527f940e199674bfe09579312964883ca58f3064382",
        "014fbcdb431ed12beb53e52f8bb4d482863493196d3431e3bd7f4ad885b29ef8",
    ),
    (90, "normal"): (
        "e0b506b56c21d3156037b95bda98b4eedcca2e95e315bd8d72bf72e242d682a2",
        "76e5c040acc1ad603fbc84dec75200f6a99af59c13dd8ef4f8cafad91aab7377",
    ),
    (118, "normal"): (
        "81c7b9b980d5d98aa15ab865d1529a75645451f121456daa0a1859abc806229b",
        "507a67f71debac6c574471e0e060f7394e5663cb4803b4023d1c7f697c5b5b8a",
    ),
    (10, "hard"): (
        "a2c1f6de30677a21d020b37af43d0a861b2c73823873ef6bb9d0d1ff9556d7da",
        "829c57d616997645fb34fc18f5864b3b39b1a4902355df665a9f0c7104bfe7aa",
    ),
    (17, "hard"): (
        "3de14106e5768bf8710d86fc14ff6d591cf5bac31d045883168fdb3754975a62",
        "6d1a7a5031936131209f043b2b4e956b8f8822ec5456beb89b91374a3dc3116b",
    ),
    (84, "hard"): (
        "463d84895e1b8f951dcb35917e0601c79bc3b4f412ddd9aa2bc5939088065b0f",
        "788ebd863ff2f840549596807d9c77927bb261d0762cf80d0c168c3baf89a959",
    ),
    (89, "hard"): (
        "c533d6eca15d937d2badaa51fbba60e695759bf212065c1986b4afce9d86b962",
        "59888e27dc379cd60e10ee12ef8cb74f6c3642d1c84a9dc9463c5bbb803a6695",
    ),
    (90, "hard"): (
        "2345ba420f8351f9245e130bed0802ee471790fee3c25f3fed784bee4ad3b29f",
        "82ec32bf9bef01acea3f5ecc1dd4a26f8ba7ece269aea688e2a8224d76402c1a",
    ),
    (118, "hard"): (
        "325424883588c2312a118e6b0de3aa4e7bcc63c702f79ad0114ef54fc89be0a9",
        "29e79edbea2bea62882dfcb908d3ec14b4549603ba6fa7329fb21414d26b5be4",
    ),
}
CONTRACTS = {
    10: (
        "Return a two-qubit circuit with the X tensor X operator, whose four-by-four "
        "matrix has ones on the reverse diagonal and zeros elsewhere. After expanding "
        "plain wrappers, use only one-qubit unitary gates, closed-control CX gates and "
        "optional barriers or global phases. Zero, one or two unused classical bits are "
        "allowed. The judge validates the submitted basis and runs a Qiskit level-1 "
        "pass manager using basis u and cx and transpiler seed 42 on the validated "
        "operations. The operator must be preserved."
    ),
    17: (
        "Given circuit, a bound numeric unitary QuantumCircuit of one to four qubits, "
        "return a circuit of the same width and complete operator using only direct "
        "standard Qiskit CX, ID, RZ, SX, X and U gates. CX must use a closed control. "
        "Barriers and overall global phase are allowed. The output must already be "
        "unrolled, with no wrappers. The input may contain graph-supported composite "
        "gates and multiple registers. Both copied and in-place results are permitted."
    ),
    84: (
        "Return a two-qubit circuit implementing a controlled one-qubit unitary of your "
        "choice, with qubit 0 as a closed control and qubit 1 as target. The control-zero "
        "block must be identity. The control-one block must be a one-qubit unitary that "
        "is not a scalar multiple of identity. The control must be unchanged on every "
        "basis input. Any equivalent implementation is allowed."
    ),
    89: (
        "Return a three-qubit circuit implementing H on qubit 2 exactly when qubits "
        "0 and 1 are both one. The operator is identity on the other control states. "
        "Any equivalent implementation is allowed."
    ),
    90: (
        "Return a four-qubit circuit implementing X on qubit 1 and H on qubit 2 "
        "exactly when the two controls, qubits 0 and 3, are both one. Preserve "
        "both controls and leave the other control subspaces unchanged. "
        "Any equivalent implementation is allowed."
    ),
    118: (
        "Return a circuit of four to seven qubits with exactly one literal top-level "
        "Qiskit C3SXGate, with ordered operands [0, 1, 2, 3]. It applies the standard "
        "positive square root of X to qubit 3 when qubits 0, 1 and 2 are all one. "
        "The full circuit operator must equal this action with identity on any "
        "spectator qubits. Additional gates are allowed if the full action is preserved."
    ),
}
COMMON_CONTRACT = (
    " Use Qiskit 2.4.2 graph-supported objects and finite numeric unitary gates, "
    "without measurements, unbound parameters, resets, classical control or "
    "classical bits except where explicitly allowed. Qubit 0 is the least "
    "significant bit of the computational basis. Operators are compared "
    "up to one global phase at absolute tolerance 1e-10 and zero relative "
    "tolerance. Explicit gate and instruction definitions without a packed matrix expand "
    "in operand order "
    "to depth eight and at most 256 instructions including wrappers and barriers. "
    "The graph message, state and cumulative process output limits are 1 MiB. "
    f"The graph allows {ROTATION_GRAPH_LIMITS.depth} levels, "
    f"{ROTATION_GRAPH_LIMITS.nodes:,} nodes, {ROTATION_GRAPH_LIMITS.edges:,} edges, "
    f"and {ROTATION_GRAPH_LIMITS.array_bytes // 1024} KiB each for array and matrix storage."
)
REFERENCE_BODIES = {
    10: """circuit = QuantumCircuit(2)
circuit.x([0, 1])
return circuit
""",
    17: """from qiskit import transpile
return transpile(
    circuit, basis_gates=['cx', 'id', 'rz', 'sx', 'x', 'u'],
    optimization_level=0, seed_transpiler=42,
)
""",
    84: """from qiskit.circuit.library import U3Gate
circuit = QuantumCircuit(2)
circuit.append(U3Gate(0.3, 0.2, 0.1).control(), [0, 1])
return circuit
""",
    89: """from qiskit.circuit.library import HGate
circuit = QuantumCircuit(3)
circuit.append(HGate().control(2), [0, 1, 2])
return circuit
""",
    90: """base = QuantumCircuit(2)
base.x(0)
base.h(1)
circuit = QuantumCircuit(4)
circuit.append(base.to_gate().control(2), [0, 3, 1, 2])
return circuit
""",
    118: """from qiskit.circuit.library import C3SXGate
circuit = QuantumCircuit(4)
circuit.append(C3SXGate(), [0, 1, 2, 3])
return circuit
""",
}


CHECK = """def check(candidate):
    from importlib.metadata import version

    import numpy as np
    from qiskit import QuantumCircuit, QuantumRegister
    from qiskit.circuit import Barrier, CircuitInstruction, ControlledGate, Gate, Instruction
    from qiskit.circuit.library import C3SXGate, GlobalPhaseGate, UnitaryGate
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Operator

    from graybench.graph_control_flow import native_operation

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for gate action checks')
    task = CONTROLLED_BASIS_TASK
    tolerance = 1e-10
    basis = {'cx', 'id', 'rz', 'sx', 'x', 'u'}

    def close(actual, expected):
        return np.allclose(actual, expected, atol=tolerance, rtol=0)

    def same_action(actual, expected):
        if actual.shape != expected.shape:
            return False
        overlap = np.vdot(expected, actual)
        return abs(overlap) > 0 and close(actual, expected * (overlap / abs(overlap)))

    def standard_name(item, operation):
        if item.is_standard_gate():
            return item.name
        kind = getattr(operation.base_class, '_standard_gate', None)
        if kind is None:
            return None
        if isinstance(operation, ControlledGate):
            if operation.ctrl_state != (1 << operation.num_ctrl_qubits) - 1:
                return None
        return CircuitInstruction.from_standard(kind, item.qubits, item.params).name

    def action(circuit, widths, classical_widths=(0,), direct_basis=None, xx=False):
        assert isinstance(circuit, QuantumCircuit), 'Expected a QuantumCircuit'
        _ = circuit.data
        source = circuit._data
        assert source.num_qubits in widths, 'Incorrect qubit count'
        assert source.num_clbits in classical_widths, 'Incorrect classical bit count'
        width = source.num_qubits
        remaining = 256
        accepted = []

        def primitives(body, mapped, depth=0):
            nonlocal remaining
            assert depth <= 8, 'Too many composite definition levels'
            _ = body.data
            data = body._data
            intrinsic = data.copy_empty_like()
            assert intrinsic.num_qubits == len(mapped), 'Invalid gate definition dimensions'
            assert depth == 0 or intrinsic.num_clbits == 0, 'Classical bits in a gate definition'
            assert not QuantumCircuit._from_circuit_data(data).num_parameters, 'Unbound parameters'
            assert np.isfinite(float(data.global_phase)), 'Invalid global phase'
            remaining -= len(data)
            assert remaining >= 0, 'Too many instructions including gate definitions'
            positions = dict(zip(intrinsic.qubits, mapped, strict=True))
            for item in data:
                operation = native_operation(item, intrinsic)
                wires = tuple(positions[bit] for bit in item.qubits)
                assert not item.clbits, 'Classical operands in a unitary circuit'
                if operation.base_class is Barrier:
                    continue
                if operation.base_class is GlobalPhaseGate:
                    assert np.isfinite(float(item.params[0])), 'Invalid global phase'
                    continue
                assert operation.num_qubits == len(wires) and operation.num_clbits == 0, (
                    'Invalid quantum gate operand count'
                )
                if isinstance(operation, ControlledGate):
                    controls = operation.num_ctrl_qubits
                    assert 1 <= controls < len(wires), 'Invalid gate control count'
                    assert 0 <= operation.ctrl_state < 1 << controls, 'Invalid gate control state'
                    base = operation.base_gate
                    assert base is None or base.num_qubits + controls == len(wires), (
                        'Invalid control or target dimensions'
                    )
                standard = standard_name(item, operation)
                if direct_basis is not None:
                    assert item.name == standard in direct_basis, (
                        'Expected direct standard output basis gates'
                    )
                plain_wrapper = type(operation) in (Gate, Instruction)
                if xx and not plain_wrapper:
                    assert len(wires) == 1 or standard == 'cx', 'Incorrect expanded XX basis'
                if standard is not None or type(operation) is UnitaryGate:
                    try:
                        # Read retained native gates as supplied, including their live parameters.
                        matrix = item.matrix
                    except (QiskitError, TypeError, ValueError) as error:
                        raise AssertionError('Invalid numeric gate') from error
                    yield matrix, wires
                else:
                    assert isinstance(operation, Gate) or type(operation) is Instruction, (
                        'Expected a finite numeric unitary gate'
                    )
                    definition = operation.definition
                    assert isinstance(definition, QuantumCircuit), (
                        'Missing explicit gate definition'
                    )
                    yield from primitives(definition, wires, depth + 1)

        result = Operator(np.eye(1 << width))
        for matrix, wires in primitives(circuit, range(width)):
            size = 1 << len(wires)
            assert (
                matrix is not None and matrix.shape == (size, size) and np.isfinite(matrix).all()
                and close(matrix.conj().T @ matrix, np.eye(size))
            ), 'Expected a finite numeric unitary'
            result = result.compose(Operator(matrix), qargs=wires)
            if xx:
                accepted.append((wires, matrix.copy()))
        return result.data, accepted

    def test_xx(circuit):
        from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager

        expected = np.fliplr(np.eye(4))
        actual, instructions = action(circuit, (2,), (0, 1, 2), xx=True)
        assert same_action(actual, expected), 'Incorrect XX operator action'
        # Compile only validated operations, without sharing candidate wrappers with the compiler.
        validated = QuantumCircuit(2)
        for wires, matrix in instructions:
            if len(wires) == 1:
                validated.unitary(matrix, wires)
            else:
                validated.cx(*wires)
        try:
            manager = generate_preset_pass_manager(
                optimization_level=1, basis_gates=['u', 'cx'], seed_transpiler=42,
            )
            compiled = manager.run(validated)
            compiled_action, _ = action(compiled, (2,), direct_basis={'u', 'cx'})
        except (AssertionError, QiskitError, TypeError, ValueError) as error:
            raise RuntimeError('Pinned level-1 transpiler failed its validated unitary') from error
        if not same_action(compiled_action, expected):
            raise RuntimeError('Pinned level-1 transpiler changed the validated action')

    def unroll_cases():
        single = QuantumCircuit(1)
        single.h(0)
        single.t(0)
        single.ry(-.371, 0)
        pinned = QuantumCircuit(2)
        pinned.h(0)
        pinned.u(.3, .1, .1, 1)
        pinned.cp(np.pi / 4, 0, 1)
        pinned.h(0)
        block = QuantumCircuit(2, name='wrapped')
        block.rx(.27, 0)
        block.cz(0, 1)
        block.h(1)
        wrapped = QuantumCircuit(2)
        wrapped.append(block.to_gate(), [1, 0])
        wrapped.global_phase = .37
        left, right = QuantumRegister(2, 'left'), QuantumRegister(1, 'right')
        split = QuantumCircuit(left, right)
        split.swap(right[0], left[1])
        split.h(left[0])
        split.ry(-.42, left[1])
        split.cx(left[0], right[0])
        triple = QuantumCircuit(3)
        triple.h(1)
        triple.ccx(1, 2, 0)
        triple.rz(.62, 1)
        wide = QuantumCircuit(4)
        wide.h([0, 3])
        wide.crx(-.31, 3, 0)
        wide.swap(1, 3)
        wide.u(.5, -.7, .91, 2)
        wide.barrier()
        wide.cx(0, 1)
        reverse = QuantumCircuit(4)
        reverse.cz(0, 3)
        reverse.rx(.18, 1)
        reverse.ry(.51, 3)
        matrix = np.eye(4, dtype=complex)
        matrix[np.ix_([1, 3], [1, 3])] = [
            [np.cos(.29), -1j * np.sin(.29)], [-1j * np.sin(.29), np.cos(.29)],
        ]
        reverse.unitary(matrix, [2, 1])
        return (QuantumCircuit(1), single, pinned, wrapped, split, triple, wide, reverse)

    def controlled(width, controls, targets, gate):
        # The target tuple is in increasing local significance, independent of physical order.
        occupied = sum(1 << bit for bit in controls + targets)
        enabled = sum(1 << bit for bit in controls)
        target_indices = [
            sum((1 << wire) for local, wire in enumerate(targets) if raw >> local & 1)
            for raw in range(1 << len(targets))
        ]
        expected = np.eye(1 << width, dtype=complex)
        for spectator in range(1 << width):
            if spectator & occupied:
                continue
            block = [spectator | enabled | index for index in target_indices]
            expected[np.ix_(block, block)] = gate
        return expected

    if task == 10:
        test_xx(candidate())
    elif task == 17:
        trials = [(circuit, circuit.num_qubits, action(circuit, (1, 2, 3, 4))[0])
                  for circuit in unroll_cases()]
        for circuit, width, expected in trials:
            actual, _ = action(candidate(circuit), (width,), direct_basis=basis)
            assert same_action(actual, expected), 'Incorrect unrolled circuit action'
    elif task == 84:
        actual, _ = action(candidate(), (2,))
        unaffected = actual[0, 0]
        assert abs(unaffected) > 0, 'Incorrect closed control action'
        actual = actual * (abs(unaffected) / unaffected)
        selected = actual[np.ix_([1, 3], [1, 3])]
        assert close(actual, controlled(2, (0,), (1,), selected)), 'Incorrect closed control action'
        assert close(selected.conj().T @ selected, np.eye(2)), 'Target action is not unitary'
        assert not close(selected, np.eye(2) * np.trace(selected) / 2), (
            'Expected a nontrivial target unitary'
        )
    else:
        h = np.array([[1, 1], [1, -1]]) / np.sqrt(2)
        x = np.array([[0, 1], [1, 0]])
        circuit = candidate()
        if task == 89:
            actual, _ = action(circuit, (3,))
            expected = controlled(3, (0, 1), (2,), h)
        elif task == 90:
            actual, _ = action(circuit, (4,))
            expected = controlled(4, (0, 3), (1, 2), np.kron(h, x))
        else:
            actual, _ = action(circuit, (4, 5, 6, 7))
            data = circuit._data
            intrinsic = data.copy_empty_like()
            positions = {bit: index for index, bit in enumerate(intrinsic.qubits)}
            literal = []
            for item in data:
                operation = native_operation(item, intrinsic)
                if operation.base_class is C3SXGate:
                    wires = tuple(positions[bit] for bit in item.qubits)
                    literal.append((wires, operation.ctrl_state))
            assert literal == [((0, 1, 2, 3), 7)], 'Incorrect literal C3SX placement or count'
            sx = ((1 + 1j) * np.eye(2) + (1 - 1j) * x) / 2
            expected = controlled(intrinsic.num_qubits, (0, 1, 2), (3,), sx)
        assert same_action(actual, expected), 'Incorrect controlled circuit action'
"""


def revised_task(task, recipe):
    number, entry = CONTROLLED_BASIS_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    argument = "circuit: QuantumCircuit" if number == 17 else ""
    prefix = "from qiskit import QuantumCircuit\n" + f"def {entry}({argument}) -> QuantumCircuit:\n"
    contract = CONTRACTS[number] + COMMON_CONTRACT
    reference = indent(REFERENCE_BODIES[number], "    ")
    if suite == "normal":
        prompt = prefix + f'    """{contract}"""\n'
    else:
        prompt = contract + f" Implement {entry}({'circuit' if number == 17 else ''}) in Python."
        reference = prefix + reference
    checker = CHECK.replace("CONTROLLED_BASIS_TASK", str(number))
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
    raise ValueError("Expected the exact pinned gate task or its exact protected revision")


class ControlledBasisJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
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
            raise ValueError("Gate action checks require their frozen graph limits")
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
            raise ValueError("Revise the gate action task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        number, _ = CONTROLLED_BASIS_RECIPES[self.recipe]
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": CONTRACTS[number] + COMMON_CONTRACT,
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
