"""Protected checks of preparation, measurements and classical feedforward."""

from graybench.graph_limits import GraphLimits
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.upstream import UpstreamJudge

CORRECTION_RECIPE = "qhe121-conditional-correction-graph-v1"
PARITY_RECIPE = "qhe128-parity-preparation-graph-v1"
BRANCH_RECIPES = {
    CORRECTION_RECIPE: (121, "conditional_two_qubit_circuit", 1),
    PARITY_RECIPE: (128, "conditional_quantum_circuit", 3),
}
OUTPUT_BYTES = 16 * 1024 * 1024
# Exact pinned digest and the digest with only the prompt and checker omitted.
SOURCE_RECORDS = {
    (121, "normal"): (
        "3bca5f10d515a75c2f5de91df64c12a0a834fc52f8ee5e400056b7f8d8136260",
        "59239b1956415544ec97e83038ce3de8a7f63377738fb9acf9df4fc3856b032b",
    ),
    (121, "hard"): (
        "0f4e98777a457f12db2cb6006750676cf7e2d6cf1240b7a334cf7466eb67cc64",
        "23fa3d9918f8f56b3b337715a2bc629fedcfb6afa77751adf1baa4c33dee360b",
    ),
    (128, "normal"): (
        "3cb50bd75513b3141794de913b79c24beec24ea2f692ed274900857ce0d94e9c",
        "989319a6ed858c0a7d852ce6ce131e2cc03804a1de67297ff58a51b6f34605ce",
    ),
    (128, "hard"): (
        "26259c45e7dadcfcacf5c1db4883c2cb8d412c9f12fdc2c4b998b84b931cca1a",
        "8b87510a596569c7cc8e25da6a6ba1c577d0438de3c1e06e822977bbda5bd8f2",
    ),
}
REQUIREMENTS = {
    121: (
        "Return a Qiskit 2.4.2 QuantumCircuit with one qubit and two classical bits "
        "in a single register named c. Apply one H gate to qubit 0 and measure it into c[0]. "
        "Perform exactly one conditional X on qubit 0 if that measured bit is 1 and no X "
        "if it is 0. Finally measure qubit 0 into c[1]."
    ),
    128: (
        "Return a Qiskit 2.4.2 QuantumCircuit with four qubits and four classical bits. "
        "Apply one H gate to each of qubits 0 through 2 and measure each into the classical "
        "bit at the same circuit position. Complete all three measurements before any "
        "condition. Apply exactly one conditional X to qubit 3 when the XOR of the three "
        "measurements is 1 and no X when it is 0. Finally measure qubit 3 into classical bit 3. "
        "Use global circuit positions regardless of the number or names of registers. "
        "Preparations and measurements on distinct qubits may be interleaved."
    ),
}
NORMAL_IMPORTS = {
    121: "from qiskit import QuantumCircuit, QuantumRegister, ClassicalRegister\n",
    128: "from qiskit.circuit import QuantumCircuit, QuantumRegister, ClassicalRegister\n"
    "from qiskit.circuit.classical import expr\n",
}
COMMON_REQUIREMENTS = (
    " Use the named H and X gates. Barriers are allowed. Use one or more IfElseOp "
    "instructions for conditional X, including nested or else blocks if desired. "
    "Conditions may use bit or register equality, or Boolean and unsigned integer "
    "expressions with comparisons, logic, bitwise operations, shifts, casts and indexing. "
    "Each index in a reached condition must be in range. Expression trees allow at most "
    "4096 nodes and depth 16 from the root. Unsigned widths are 1 through 1024 bits. "
    "A classical bit starts at 0 before measurement. Register values use the first "
    "register bit as the least significant bit. Other operations and classical storage "
    "are outside this contract. Use register-backed bits and at most 256 instructions "
    "including branch instructions, with at most eight conditional levels. The graph "
    "message, state and cumulative process output limits are 16 MiB."
)

# The private checker is staged only for the trusted judge. MEASURED_COUNT is
# replaced by the recipe's fixed number of initially measured bits.
CHECK = """def check(candidate):
    import operator
    from importlib.metadata import version

    from qiskit import ClassicalRegister, QuantumCircuit
    from qiskit.circuit import Barrier, Clbit, IfElseOp, Measure
    from qiskit.circuit.classical import expr, types
    from qiskit.circuit.library import HGate, XGate
    from qiskit.exceptions import QiskitError

    from graybench.graph_control_flow import native_operation

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for conditional preparation checking')
    measured_count = MEASURED_COUNT
    width = 1 if measured_count == 1 else 4
    target = width - 1
    cases = range(1 << measured_count)
    remaining = [256]

    def view(circuit, qubits, clbits):
        data = circuit._data
        intrinsic = data.copy_empty_like()
        assert intrinsic.num_qubits == len(qubits) and intrinsic.num_clbits == len(clbits), (
            'Incorrect quantum or classical width'
        )
        remaining[0] -= len(data)
        assert remaining[0] >= 0, 'Instruction limit exceeded'
        return (
            [item for item in data if item.operation.base_class is not Barrier],
            intrinsic,
            dict(zip(intrinsic.qubits, qubits, strict=True)),
            dict(zip(intrinsic.clbits, clbits, strict=True)),
        )

    def positions(instruction, qpos, cpos):
        assert all(bit in qpos for bit in instruction.qubits), 'Unknown qubit operand'
        assert all(bit in cpos for bit in instruction.clbits), 'Unknown classical operand'
        qubits = tuple(qpos[bit] for bit in instruction.qubits)
        clbits = tuple(cpos[bit] for bit in instruction.clbits)
        assert len(set(qubits)) == len(qubits) and len(set(clbits)) == len(clbits), (
            'Duplicate operands'
        )
        return qubits, clbits

    def bit_reader(target_bit, cpos):
        bits = tuple(target_bit) if type(target_bit) is ClassicalRegister else (target_bit,)
        assert all(type(bit) is Clbit and bit in cpos for bit in bits), (
            'Condition reads a bit outside its enclosing circuit'
        )
        positions = tuple(cpos[bit] for bit in bits)
        return lambda assignment: sum(
            ((assignment >> position) & 1) << index
            for index, position in enumerate(positions)
        )

    def normalizer(kind):
        if type(kind) is types.Bool:
            return bool
        assert type(kind) is types.Uint and 1 <= kind.width <= 1024, (
            'Expected a Boolean or bounded unsigned integer expression'
        )
        mask = (1 << kind.width) - 1
        return lambda value: int(value) & mask

    binary = {
        expr.Binary.Op.BIT_AND: operator.and_,
        expr.Binary.Op.BIT_OR: operator.or_,
        expr.Binary.Op.BIT_XOR: operator.xor,
        expr.Binary.Op.LOGIC_AND: lambda a, b: bool(a) and bool(b),
        expr.Binary.Op.LOGIC_OR: lambda a, b: bool(a) or bool(b),
        expr.Binary.Op.EQUAL: operator.eq,
        expr.Binary.Op.NOT_EQUAL: operator.ne,
        expr.Binary.Op.LESS: operator.lt,
        expr.Binary.Op.LESS_EQUAL: operator.le,
        expr.Binary.Op.GREATER: operator.gt,
        expr.Binary.Op.GREATER_EQUAL: operator.ge,
    }

    def compile_expression(node, cpos):
        # Validate references and operation types for all blocks. Evaluate values
        # only for assignments that actually reach a condition.
        normalize = normalizer(node.type)
        if type(node) is expr.Var:
            read = bit_reader(node.var, cpos)
            return lambda assignment: normalize(read(assignment))
        if type(node) is expr.Value:
            assert type(node.value) in (bool, int) and node.value >= 0, 'Invalid bit literal'
            value = normalize(node.value)
            assert value == node.value, 'Literal exceeds its declared type'
            return lambda _assignment: value
        if type(node) is expr.Cast:
            operand = compile_expression(node.operand, cpos)
            return lambda assignment: normalize(operand(assignment))
        if type(node) is expr.Index:
            assert type(node.target.type) is types.Uint, 'Classical index requires an integer'
            target_value = compile_expression(node.target, cpos)
            index_value = compile_expression(node.index, cpos)
            width = node.target.type.width

            def indexed(assignment):
                index = index_value(assignment)
                assert 0 <= index < width, 'Classical index outside its unsigned integer'
                return normalize((target_value(assignment) >> index) & 1)

            return indexed
        if type(node) is expr.Unary:
            operand = compile_expression(node.operand, cpos)
            if node.op is expr.Unary.Op.LOGIC_NOT:
                return lambda assignment: not operand(assignment)
            if node.op is expr.Unary.Op.BIT_NOT:
                if type(node.type) is types.Bool:
                    return lambda assignment: not operand(assignment)
                return lambda assignment: normalize(~operand(assignment))
        if type(node) is expr.Binary:
            left = compile_expression(node.left, cpos)
            right = compile_expression(node.right, cpos)
            if node.op in binary:
                operation = binary[node.op]
                return lambda assignment: normalize(operation(left(assignment), right(assignment)))
            if node.op in (expr.Binary.Op.SHIFT_LEFT, expr.Binary.Op.SHIFT_RIGHT):
                assert type(node.type) is types.Uint, 'Shift requires an unsigned integer'
                width = node.type.width
                shift_left = node.op is expr.Binary.Op.SHIFT_LEFT
                operation = operator.lshift if shift_left else operator.rshift

                def shifted(assignment):
                    value, offset = left(assignment), right(assignment)
                    return 0 if offset >= width else normalize(operation(value, offset))

                return shifted
        raise AssertionError('Unsupported measured-bit condition')

    def compile_condition(condition, cpos):
        if type(condition) is tuple:
            bit, expected = condition
            read = bit_reader(bit, cpos)
            return lambda assignment: read(assignment) == expected
        assert type(condition.type) is types.Bool, 'Condition must be Boolean'
        return compile_expression(condition, cpos)

    def correction_table(items, intrinsic, qpos, cpos, assignments, depth):
        totals = dict.fromkeys(assignments, 0)
        for item in items:
            qubits, clbits = positions(item, qpos, cpos)
            if type(item.operation) is not IfElseOp:
                assert depth > 0 and item.operation.base_class is XGate and item.name == 'x', (
                    'Expected a conditional X operation'
                )
                assert qubits == (target,) and not clbits and not item.params, (
                    'Incorrect correction target'
                )
                for assignment in assignments:
                    totals[assignment] += 1
                continue
            assert depth < 8 and len(item.params) in (1, 2), 'Invalid conditional nesting'
            try:
                condition = native_operation(item, intrinsic).condition
            except (QiskitError, ValueError) as exc:
                raise AssertionError('Invalid conditional operands') from exc
            test = compile_condition(condition, cpos)
            selected = ([], [])
            for assignment in assignments:
                selected[0 if test(assignment) else 1].append(assignment)
            for branch, block in enumerate(item.params):
                counts = correction_table(*view(block, qubits, clbits), selected[branch], depth + 1)
                for assignment, count in counts.items():
                    totals[assignment] += count
        return totals

    circuit = candidate()
    assert isinstance(circuit, QuantumCircuit), 'Expected a QuantumCircuit'
    assert not circuit.parameters, 'Unbound circuit parameters'
    items, intrinsic, qpos, cpos = view(circuit, range(width), range(measured_count + 1))
    if measured_count == 1:
        registers = intrinsic.cregs
        assert len(registers) == 1 and registers[0].name == 'c' and (
            tuple(cpos[bit] for bit in registers[0]) == (0, 1)
        ), 'Expected the two-bit classical register named c'
    assert items, 'Missing final measurement'
    final = items[-1]
    assert final.operation.base_class is Measure and not final.params and (
        positions(final, qpos, cpos) == ((target,), (measured_count,))
    ), 'Incorrect final measurement'
    prefix_end = next(
        (index for index, item in enumerate(items[:-1]) if type(item.operation) is IfElseOp),
        len(items) - 1,
    )
    prepared, measured = set(), set()
    for item in items[:prefix_end]:
        qubits, clbits = positions(item, qpos, cpos)
        assert len(qubits) == 1 and qubits[0] < measured_count, 'Incorrect preparation target'
        qubit = qubits[0]
        if item.operation.base_class is HGate and item.name == 'h':
            assert qubit not in prepared and not clbits and not item.params, (
                'Expected one Hadamard per prepared wire'
            )
            prepared.add(qubit)
        else:
            assert (
                item.operation.base_class is Measure and clbits == (qubit,) and not item.params
            ), 'Incorrect preparation measurements'
            assert qubit in prepared and qubit not in measured, 'Hadamard must precede measurement'
            measured.add(qubit)
    assert prepared == measured == set(range(measured_count)), (
        'Incomplete preparation and measurements before correction'
    )
    corrections = items[prefix_end:-1]
    assert corrections and all(type(item.operation) is IfElseOp for item in corrections), (
        'Expected only conditional corrections before the final measurement'
    )
    expected = {value: value.bit_count() % 2 for value in cases}
    actual = correction_table(corrections, intrinsic, qpos, cpos, cases, 0)
    assert actual == expected, 'Incorrect conditional correction truth table'
"""


def revised_task(task, recipe):
    number, entry_point, measured = BRANCH_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    requirement = REQUIREMENTS[number] + COMMON_REQUIREMENTS
    prompt = (
        NORMAL_IMPORTS[number] + f"def {entry_point}():\n" + '    """' + requirement + '"""\n'
        if suite == "normal"
        else requirement + f" Implement {entry_point}() in Python."
    )
    checker = CHECK.replace("MEASURED_COUNT", str(measured))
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
        and (identity(context) == context_digest)
    ):
        return task
    raise ValueError("Expected the exact pinned task or its exact conditional preparation revision")


class BranchPreparationJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("trusted_observation_policy", None) is not None
        ):
            raise ValueError("Conditional preparation requires individual delta graph calls")
        limits = GraphLimits(message_bytes=OUTPUT_BYTES, depth=128)
        if (
            kwargs.pop("output_limit", OUTPUT_BYTES) != OUTPUT_BYTES
            or kwargs.pop("graph_limits", limits) != limits
            or kwargs.pop("graph_state_limit", None) not in (None, OUTPUT_BYTES)
        ):
            raise ValueError("Conditional preparation requires its frozen graph limits")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            output_limit=OUTPUT_BYTES,
            graph_limits=limits,
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.recipe)

    def configuration(self, task):
        if self.revise(task) != task:
            raise ValueError(
                "Revise the conditional preparation task before generation and judgment"
            )
        payload, inner = self.inner.configuration(task)
        number, _, measured = BRANCH_RECIPES[self.recipe]
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": REQUIREMENTS[number] + COMMON_REQUIREMENTS,
            "classical_outcomes": 1 << measured,
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
