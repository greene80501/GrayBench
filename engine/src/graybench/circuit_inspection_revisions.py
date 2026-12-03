"""Protected circuit inspection and editing conditions for pinned QHE tasks."""

from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.rotation_revisions import OUTPUT_BYTES, ROTATION_GRAPH_LIMITS
from graybench.upstream import UpstreamJudge

INSPECTION_RECIPES = {
    "qhe74-split-barriers-graph-v1": (74, "split_circuit_at_barriers"),
    "qhe79-count-instructions-graph-v1": (79, "count_instructions"),
    "qhe80-count-gates-graph-v1": (80, "count_gates"),
    "qhe95-remove-barriers-graph-v1": (95, "remove_barrier"),
    "qhe99-remove-unbound-gates-graph-v1": (99, "remove_unassigned_parameterized_gates"),
}
SOURCE_RECORDS = {
    (74, "normal"): (
        "28830faa398c62efce040b12f2b041168e4e471360e2c275fc495b367805c81f",
        "9951ffea877e1ad2735ced398318863778a4dfd95032e037ae09eb2825b7ce36",
    ),
    (74, "hard"): (
        "b77ed36820daea19718288749052c038eed23a09fdb19d4851dca29594c142e0",
        "a18b8443fafefba6f095db69d4016b91ac24061e79934359d9a0bc506bbba7d4",
    ),
    (79, "normal"): (
        "a6d77768928c756373ba87f6b840fa9f5682f0a7a63cc3159a75a0aa6ac690ab",
        "099ffa6189caedd37a9a50c541b2d7233b4f426b3eac30a3b70ce20ca2058cf2",
    ),
    (79, "hard"): (
        "fc592e6be8a37c77a77cea0b7ba8e3186296a4a3d6aad776c770e24d7905a5dd",
        "98eea462d2c02e7dbeebef875e136e92c419c98afeeb17dc9b531d73aa33eb42",
    ),
    (80, "normal"): (
        "9a653a043c457a9904609df031a7a1db097ec7de1667203135d983e0038175ea",
        "5fd63f144eeec32f972661bee81bbe9ae9e82bfba99ed85bddd40d6f3ca19083",
    ),
    (80, "hard"): (
        "3640d87418c0b4bc50b481aa9defba4dbaca958a88e20e28330fbce4a41af66f",
        "bd201558d98f60a439fd34790a27d14f58093aca29c59478d1cf0c28716b0836",
    ),
    (95, "normal"): (
        "a7b6cd6f03f4870353c6face0265a8f3fcd164f302ba8e9829df41bebe0dc85c",
        "bec285f1d568b9ba8f96cc3999b99fe0692660245a70b407d5e32be08c2c881e",
    ),
    (95, "hard"): (
        "3e3b39f6a20f80e504460dd024b17c935adc097baaaf152b2d002c6d1ddb4525",
        "5e0738b9891c2b45a488f85488283b30c0bcdb3c8e9ad68b77c54d2a8b62c095",
    ),
    (99, "normal"): (
        "5546ce632a17af790c385de47557e168c25e5758bcf5bb6f3c85a015c1ba7c1c",
        "ff925eead2e9d0db65063663841126611bf890493c275e5db83340e140f038da",
    ),
    (99, "hard"): (
        "9b7e31a978da43af9a39132d1b6db0d255fd47cad026ca20fdef5ee323f60c1d",
        "ab5971ddfd3c978ab3f92ddb76f403862e8864723c2de9fa3b48ea7c6beec952",
    ),
}
REQUIREMENTS = {
    74: (
        "Split the circuit at each top-level Barrier and return the segments as a list of "
        "circuits in order. Omit the separating barriers. Keep empty segments for leading, "
        "trailing and adjacent separators. An empty input has one empty segment. Preserve "
        "the original circuit registers and global phase on each segment, and all retained "
        "instructions in their original order. Treat branch blocks and gate definitions "
        "as parts of their containing instructions."
    ),
    79: (
        "Return the total top-level instruction count as a Python or NumPy integer. Count "
        "each recorded instruction instance, including barriers, delays, measurements, "
        "resets, repeated operations, composite operations and control-flow operations. "
        "Do not expand their definitions or blocks. Preserve the input circuit structure. "
        "Circuit name, metadata and instruction labels are ignored."
    ),
    80: (
        "Return the top-level Qiskit Gate count as a Python or NumPy integer. Each Gate "
        "instance counts once, including symbolic and composite Gates. Do not count "
        "other Instruction types, barriers, delays, measurements, resets or control-flow "
        "operations. Do not expand definitions or blocks. Preserve the input circuit structure. "
        "Circuit name, metadata and instruction labels are ignored."
    ),
    95: (
        "Return the circuit with all Barrier instructions removed at the top level and "
        "recursively from control-flow blocks. Preserve all other instructions and their "
        "operands, parameters, control conditions and definitions. Ordinary Gate and "
        "Instruction definitions remain encapsulated. Preserve the order of operations "
        "sharing a quantum or classical wire, including classical reads by a condition. "
        "Operations on disjoint wires may reorder. Instructions without operands retain "
        "their order relative to each other."
    ),
    99: (
        "Return the circuit with every top-level Qiskit Gate that has any unbound parameter "
        "removed. This includes parameters in expressions and in later argument positions. "
        "Keep bound Gates and all non-Gate instructions in order, even if a non-Gate "
        "instruction has a free parameter. Leave nested blocks and definitions of retained "
        "instructions unchanged."
    ),
}
EDITING_RULE = (
    " Preserve qubit and classical-bit order, register names and memberships, numeric "
    "global phase, and retained operation values and wire assignments. Circuit name, "
    "metadata and labels are ignored. The input can be edited in place or copied."
)
INPUT_RULE = (
    " Inputs are plain Qiskit 2.4.2 QuantumCircuit values with register-owned wires, "
    "graph-supported instructions and no runtime variables or stretches. There are up to "
    "8 qubits, 8 classical bits and 64 instructions per circuit or block. Conditions on "
    "bits or registers in if/else and while loops, plus for-loop blocks and ordinary "
    "explicit definitions, are supported. Global phases are finite numeric values. "
    "The limits are 16 nested blocks or definitions and 4,096 operations per packed "
    "block tree. Explicit for-loop index lists have at most 4,096 values. "
    "The graph message, state and cumulative process output limits are 1 MiB. "
    f"The transport allows {ROTATION_GRAPH_LIMITS.depth} graph levels, "
    f"{ROTATION_GRAPH_LIMITS.nodes:,} nodes, {ROTATION_GRAPH_LIMITS.edges:,} edges and "
    f"{ROTATION_GRAPH_LIMITS.array_bytes // 1024} KiB each for array and matrix storage."
)


def requirements(number):
    editing = EDITING_RULE if number in (74, 95, 99) else ""
    return REQUIREMENTS[number] + editing + INPUT_RULE


CHECK = """def check(candidate):
    from importlib.metadata import version

    import numpy as np
    from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
    from qiskit.circuit import Barrier, Clbit, ControlledGate, Delay, ForLoopOp, Gate
    from qiskit.circuit import IfElseOp, Instruction, Parameter, WhileLoopOp

    from graybench.graph_control_flow import native_operation

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for circuit inspection')

    task = INSPECTION_TASK
    ordered = task != 95

    empty = QuantumCircuit()
    gaps = QuantumCircuit(2)
    gaps.barrier()
    gaps.barrier(1)
    gaps.h(0)
    gaps.barrier()
    gaps.cx(0, 1)
    gaps.barrier(0)

    left, right = QuantumRegister(1, 'left'), QuantumRegister(2, 'right')
    flag, memory = ClassicalRegister(1, 'flag'), ClassicalRegister(2, 'memory')
    named = QuantumCircuit(left, right, flag, memory, global_phase=0.375)
    named.h(right[0])
    named.s(left[0])
    named.cx(left[0], right[1])
    named.measure(right[1], memory[1])
    named.barrier(left[0])
    named.delay(7, left[0])
    named.reset(right[0])
    named.rx(0.17, right[1])
    named.measure(right[0], flag[0])

    wrapped = QuantumCircuit(3, 1, global_phase=0.12)
    inner = QuantumCircuit(2, name='atomic')
    inner.s(0)
    inner.cx(0, 1)
    wrapped.append(inner.to_gate(), [2, 0])
    inner.barrier(0)
    inner.y(1)
    wrapped.append(inner.to_instruction(), [1, 2])
    ordinary = Gate('barrier', 1, [])
    ordinary.definition = QuantumCircuit(1)
    ordinary.definition.x(0)
    wrapped.append(ordinary, [1])
    wrapped.barrier()
    wrapped.sx(1)
    wrapped.measure(2, 0)

    theta, phi = Parameter('theta'), Parameter('phi')
    branch = QuantumCircuit(3, 2, global_phase=0.4)
    branch.h(0)
    branch.measure(0, 0)
    branch.barrier()
    with branch.if_test((branch.clbits[0], 1)) as otherwise:
        branch.delay(37, 1)
        branch.x(1)
        branch.ry(2 * theta, 1)
        branch.barrier(1, 2)
        with branch.for_loop(range(10**12)):
            branch.barrier(2)
            branch.h(2)
    with otherwise:
        branch.barrier(2)
        branch.reset(2)
    with branch.while_loop((branch.clbits[1], 1)):
        branch.barrier(0)
        branch.measure(0, 1)

    implicit_read = QuantumCircuit(2, 1)
    implicit_read.h(0)
    implicit_read.measure(0, 0)
    body = QuantumCircuit(1)
    body.barrier(0)
    body.x(0)
    implicit_read.append(IfElseOp((implicit_read.clbits[0], 1), body), [1], [])

    symbolic = QuantumCircuit(2, 1, global_phase=0.25)
    symbolic.rx(0.61, 1)
    symbolic.ry(2 * theta, 0)
    symbolic.u(0.31, -0.42, theta + phi, 1)
    symbolic.barrier(0)
    symbolic.delay(phi, 0)
    symbolic.cz(1, 0)
    symbolic.rz(-0.56, 0)
    symbolic.measure(0, 0)

    repeated = QuantumCircuit(5, 2)
    repeated.x(4)
    for _ in range(9):
        repeated.s(4)
    repeated.barrier(4)
    repeated.cz(4, 1)
    repeated.measure(4, 1)

    def topology(circuit):
        def registers(items):
            return tuple((type(r), r.name, tuple(circuit.find_bit(bit).index for bit in r))
                         for r in items)
        return (
            tuple(type(bit) for bit in circuit.qubits),
            tuple(type(bit) for bit in circuit.clbits),
            registers(circuit.qregs), registers(circuit.cregs), circuit.global_phase,
        )

    def parameter_value(value):
        if isinstance(value, np.ndarray):
            return ('array', value.shape, tuple(value.ravel().tolist()))
        if isinstance(value, (list, tuple, range)):
            return tuple(parameter_value(item) for item in value)
        return value

    def definition_value(submitted, operation, depth):
        definition = getattr(submitted, '_definition', None)
        if definition is None:
            return ()
        snapshot = describe(definition, depth=depth)
        if type(submitted) not in (Gate, Instruction, ControlledGate):
            reference = operation.to_mutable()
            reference._definition = None
            standard = reference.definition
            if standard is not None and describe(standard, depth=depth) == snapshot:
                return ()
        return (snapshot,)

    def control_value(submitted, operation, depth):
        if not isinstance(submitted, ControlledGate):
            return None
        assert depth <= 16, 'Controlled base nesting exceeds the contract'
        base = submitted.base_gate
        details = None
        if base is not None:
            original = operation.base_gate or base
            details = (
                base.base_class, base.name, base.num_qubits, base.num_clbits,
                tuple(parameter_value(value) for value in base.params),
                definition_value(base, original, depth + 1),
                control_value(base, original, depth + 1),
            )
        return submitted.num_ctrl_qubits, submitted.ctrl_state, details

    def describe(circuit, omit=None, recursive=False, items=None, depth=0):
        assert type(circuit) is QuantumCircuit, 'Expected a QuantumCircuit'
        assert depth <= 16, 'Circuit definition or block nesting exceeds the contract'
        data = circuit._data
        intrinsic = data.copy_empty_like()
        qpos = {bit: i for i, bit in enumerate(intrinsic.qubits)}
        cpos = {bit: i for i, bit in enumerate(intrinsic.clbits)}
        records = []
        for item in data if items is None else items:
            submitted = item.operation
            operation = native_operation(item, intrinsic)
            if omit is not None and omit(operation):
                continue
            wires = tuple(qpos[bit] for bit in item.qubits)
            classical = tuple(cpos[bit] for bit in item.clbits)
            condition_wires = ()
            blocks = ()
            if isinstance(operation, (IfElseOp, WhileLoopOp)):
                selector, expected = operation.condition
                if isinstance(selector, Clbit):
                    condition_wires = (cpos[selector],)
                    selector = ('bit', condition_wires[0])
                else:
                    condition_wires = tuple(cpos[bit] for bit in selector)
                    selector = ('register', selector.name, condition_wires)
                params = (selector, int(expected))
            elif isinstance(operation, ForLoopOp):
                indexset, loop_parameter, _ = operation.params
                values = indexset
                if not isinstance(indexset, range) or len(indexset[:4097]) <= 4096:
                    values = tuple(indexset)
                params = (values, loop_parameter)
            else:
                params = tuple(parameter_value(param) for param in operation.params)
            if isinstance(operation, (IfElseOp, ForLoopOp, WhileLoopOp)):
                blocks = tuple(
                    describe(block, omit if recursive else None, recursive, depth=depth + 1)
                    for block in operation.blocks
                )
            else:
                blocks = definition_value(submitted, operation, depth + 1)
            delay_unit = operation.unit if isinstance(operation, Delay) else None
            controls = control_value(submitted, operation, depth)
            records.append((operation.base_class, operation.name, wires, classical,
                            condition_wires, params, delay_unit, controls, blocks))
        if ordered:
            actions = tuple(records)
        else:
            # Each operation appears on every wire it touches. Disjoint operations
            # can commute without changing any of these traces.
            actions = (
                tuple(row for row in records if not row[2] and not row[3] and not row[4]),
                tuple(tuple(row for row in records if i in row[2]) for i in qpos.values()),
                tuple(tuple(row for row in records if i in row[3] or i in row[4])
                      for i in cpos.values()),
            )
        return topology(circuit), actions

    def barrier(operation):
        return operation.base_class is Barrier

    def unbound_gate(operation):
        return isinstance(operation, Gate) and operation.is_parameterized()

    for source in (empty, gaps, named, wrapped, branch, implicit_read, symbolic, repeated):
        if task in (79, 80):
            before = describe(source)
            operations = [item.operation for item in source.data]
            expected = (
                len(operations) if task == 79 else sum(isinstance(op, Gate) for op in operations)
            )
            actual = candidate(source)
            assert type(actual) is int or isinstance(actual, np.integer), (
                'Expected an integer count'
            )
            assert actual == expected, 'Incorrect instruction or gate count'
            assert describe(source) == before, 'Counting changed the input circuit'
        elif task == 74:
            groups = [[]]
            for item in source._data:
                if barrier(item.operation):
                    groups.append([])
                else:
                    groups[-1].append(item)
            expected = [describe(source, items=group) for group in groups]
            actual = candidate(source)
            assert type(actual) is list and len(actual) == len(expected), (
                'Incorrect circuit segments'
            )
            assert [describe(segment) for segment in actual] == expected, 'Incorrect split circuit'
        else:
            expect = describe(source, barrier if task == 95 else unbound_gate, task == 95)
            actual = candidate(source)
            assert describe(actual) == expect, 'Incorrect edited circuit'
"""


def revised_task(task, recipe):
    number, entry = INSPECTION_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    contract = requirements(number)
    if suite == "normal":
        extra = {
            74: "from qiskit.circuit import Barrier\n",
            80: "from qiskit.circuit import Gate\n",
        }
        result = {
            74: " -> list[QuantumCircuit]",
            79: " -> int",
            80: " -> int",
            99: " -> QuantumCircuit",
        }.get(number, "")
        prompt = (
            "from qiskit import QuantumCircuit\n"
            + extra.get(number, "")
            + f"def {entry}(circuit: QuantumCircuit){result}:\n"
            + f'    """{contract}"""\n'
        )
    else:
        prompt = contract + f" Implement {entry}(circuit) in Python."
    checker = CHECK.replace("INSPECTION_TASK", str(number))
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
    raise ValueError("Expected the exact pinned task or its exact circuit inspection revision")


class CircuitInspectionJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        limits = ROTATION_GRAPH_LIMITS
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", OUTPUT_BYTES) != OUTPUT_BYTES
            or kwargs.pop("graph_limits", limits) != limits
            or kwargs.pop("graph_state_limit", None) not in (None, OUTPUT_BYTES)
        ):
            raise ValueError("Circuit inspection requires its frozen delta graph limits")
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
            raise ValueError("Revise the circuit inspection task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        number, _ = INSPECTION_RECIPES[self.recipe]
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
