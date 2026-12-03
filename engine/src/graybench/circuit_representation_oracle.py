"""Trusted DAG and OpenQASM structural and semantic checks."""

import re
from dataclasses import fields
from importlib.metadata import version

import numpy as np
from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister, qasm2
from qiskit.circuit import Barrier, Clbit, Gate, IfElseOp, Instruction, Measure, Reset
from qiskit.circuit.library import (
    GlobalPhaseGate,
    SwapGate,
    UnitaryGate,
)
from qiskit.converters import dag_to_circuit
from qiskit.dagcircuit import DAGCircuit
from qiskit.exceptions import QiskitError
from qiskit.quantum_info import Operator

from graybench.graph_control_flow import native_operation

REPRESENTATION_TASK = None
IDENTIFIER = r"[A-Za-z_][A-Za-z_0-9]{0,31}"


def close(a, b):
    return np.allclose(a, b, atol=1e-10, rtol=0)


def equivalent(actual, expected):
    overlap = np.vdot(expected, actual)
    return abs(overlap) > 0 and close(actual, expected * (overlap / abs(overlap)))


def clean_program(source, dialect):
    assert type(source) is str and 0 < len(source) <= 8192 and source.isascii(), (
        "Expected bounded ASCII OpenQASM source"
    )
    # Both sources may contain line comments. QASM 3 also has block comments.
    comments = r"//[^\r\n]*|/\*[\s\S]*?\*/" if dialect == 3 else r"//[^\r\n]*"
    clean = re.sub(comments, " ", source).strip()
    prefix = r"OPENQASM\s+2\.0\s*;" if dialect == 2 else r"OPENQASM\s+3(?:\.0)?\s*;"
    assert re.match(prefix, clean), f"Expected an OpenQASM {dialect} program"
    assert clean.count(";") <= 128, "OpenQASM statement limit exceeded"
    assert re.fullmatch(r'[A-Za-z_0-9\s.,;=+*/^()%{}\[\]<>!&|~@"-]+', clean), (
        "Unsupported OpenQASM character"
    )
    include = "qelib1.inc" if dialect == 2 else "stdgates.inc"
    strings = list(re.finditer(r'"[^"\r\n]*"', clean))
    directives = re.findall(r'\binclude\b\s*"([^"\r\n]*)"\s*;', clean)
    assert len(directives) <= 1 and all(name == include for name in directives), (
        "Only the dialect's standard include is allowed"
    )
    quoted = [item.group()[1:-1] for item in strings]
    if dialect == 2:
        assert len(strings) == len(directives), "Unexpected OpenQASM 2 string literal"
    else:
        assert quoted.count(include) == len(directives) and all(
            value == include or re.fullmatch(r"[01]{1,4}", value) for value in quoted
        ), "Expected the standard include or a bounded classical bitstring"
    assert clean.count('"') == 2 * len(strings), "Invalid OpenQASM include literal"
    stack = []
    for char in clean:
        if char in "([{":
            stack.append(char)
            assert len(stack) <= 24, "OpenQASM expression nesting exceeds the limit"
        elif char in ")]}":
            assert stack and stack.pop() == {")": "(", "]": "[", "}": "{"}[char], (
                "Unbalanced OpenQASM delimiters"
            )
    assert not stack, "Unbalanced OpenQASM delimiters"
    return clean


def parse_qasm2(clean):
    assert not re.search(r"\b(?:if|opaque)\b", clean), "Unsupported OpenQASM 2 statement"
    assert clean.count(";") + clean.count("{") <= 128, "OpenQASM 2 statement limit exceeded"
    declarations = re.findall(rf"\b(qreg|creg)\s+{IDENTIFIER}\s*\[\s*([1-4])\s*\]\s*;", clean)
    assert len(declarations) == len(re.findall(r"\b(?:qreg|creg)\b", clean)), (
        "Expected bounded OpenQASM 2 register declarations"
    )
    assert all(
        sum(int(size) for kind, size in declarations if kind == role) <= 4
        for role in ("qreg", "creg")
    ), "OpenQASM register extent exceeds four bits"
    # The pinned exporter emits swap with qelib1.inc, whose strict variant lacks it.
    # Never install a constructor for a gate declared by the submitted program.
    standard_include = re.search(r'\binclude\s*"qelib1[.]inc"\s*;', clean)
    declares_swap = re.search(r"\bgate\s+swap\b", clean)
    extra = (
        (qasm2.CustomInstruction("swap", 0, 2, SwapGate, builtin=True),)
        if standard_include and not declares_swap
        else ()
    )
    try:
        return qasm2.loads(
            clean,
            include_path=(),
            custom_instructions=extra,
            strict=True,
        )
    except (qasm2.QASM2ParseError, TypeError, ValueError, RecursionError, ArithmeticError) as exc:
        raise AssertionError("Could not import the OpenQASM 2 program") from exc


def parse_qasm3(clean):
    from openqasm3 import ast, parse
    from openqasm3.parser import QASM3ParsingError
    from qiskit_qasm3_import import ConversionError, convert
    from qiskit_qasm3_import.converter import _STDGATES

    assert "**" not in clean, "OpenQASM 3 power expressions are outside the declared subset"
    try:
        program = parse(clean)
    except (QASM3ParsingError, ValueError, RecursionError) as exc:
        raise AssertionError("Could not parse the OpenQASM 3 program") from exc
    pending = [program]
    nodes = 0
    while pending:
        value = pending.pop()
        if isinstance(value, ast.QASMNode):
            nodes += 1
            assert nodes <= 4096, "OpenQASM 3 syntax tree exceeds the node limit"
            assert type(value) not in (ast.RangeDefinition, ast.DiscreteSet, ast.Concatenation), (
                "Range, set and concatenated operands are unsupported"
            )
            if type(value) is ast.IntegerLiteral:
                assert abs(value.value) <= 1_000_000, "OpenQASM 3 integer literal exceeds the limit"
            if type(value) is ast.BinaryExpression:
                assert value.op.name not in ("<<", ">>", "**"), "Unsupported numeric expression"
            pending.extend(getattr(value, field.name) for field in fields(value))
        elif type(value) in (list, tuple):
            pending.extend(value)
    dimensions = {"q": 0, "c": 0}
    arities = {name: width for name, (_, _, width) in _STDGATES.items()}
    arities["U"] = 1
    definitions = {
        node.name.name: node
        for node in program.statements
        if type(node) is ast.QuantumGateDefinition
    }
    arities.update((name, len(node.qubits)) for name, node in definitions.items())
    remaining = 128

    def validate(statements, depth=0, gate=False):
        nonlocal remaining
        assert depth <= 4, "OpenQASM 3 block nesting exceeds the limit"
        for node in statements:
            remaining -= 1
            assert remaining >= 0, "OpenQASM 3 statement limit exceeded"
            assert not node.annotations, "OpenQASM 3 annotations are unsupported"
            kind = type(node)
            if kind in (ast.QuantumGate, ast.QuantumPhase):
                assert len(node.modifiers) <= 3, "OpenQASM 3 modifier count exceeds the limit"
                controls = 0
                for modifier in node.modifiers:
                    assert modifier.modifier.name in ("ctrl", "negctrl", "inv"), (
                        "Unsupported gate modifier"
                    )
                    arg = modifier.argument
                    assert arg is None or (
                        type(arg) is ast.IntegerLiteral and 1 <= arg.value <= 4
                    ), "Gate modifier arity exceeds the declared bounds"
                    if modifier.modifier.name != "inv":
                        controls += 1 if arg is None else arg.value
                width = 0 if kind is ast.QuantumPhase else arities.get(node.name.name)
                assert width is not None and width + controls == len(node.qubits) <= 4, (
                    "Gate operands and modifiers exceed the declared width"
                )
                continue
            if kind is ast.QuantumBarrier:
                continue
            if gate:
                raise AssertionError("Gate bodies must contain unitary operations")
            if kind in (ast.QuantumMeasurementStatement, ast.QuantumReset):
                continue
            if kind is ast.BranchingStatement:
                validate(node.if_block, depth + 1)
                validate(node.else_block, depth + 1)
                continue
            assert depth == 0, "Declarations and includes must be top-level"
            if kind is ast.Include:
                assert node.filename == "stdgates.inc", "Only the standard include is allowed"
            elif kind is ast.QuantumGateDefinition:
                assert 1 <= len(node.qubits) <= 4 and len(node.arguments) <= 16, (
                    "Gate definition arity exceeds the declared bounds"
                )
                validate(node.body, depth + 1, gate=True)
            else:
                if kind is ast.QubitDeclaration:
                    which, size = "q", node.size
                else:
                    assert kind is ast.ClassicalDeclaration and type(node.type) is ast.BitType, (
                        "Unsupported OpenQASM 3 declaration"
                    )
                    assert node.init_expression is None or (
                        type(node.init_expression) is ast.QuantumMeasurement
                    ), "Only measurement may initialize classical bits"
                    which, size = "c", node.type.size
                assert size is None or (
                    type(size) is ast.IntegerLiteral and 1 <= size.value <= 4
                ), "Expected a literal register size of at most four"
                dimensions[which] += 1 if size is None else size.value
                assert dimensions[which] <= 4, "OpenQASM register extent exceeds four bits"

    validate(program.statements)
    measured = {}
    path = set()

    def measure(nodes):
        count, depth = 0, 0
        for node in nodes:
            count += 1
            if type(node) is ast.BranchingStatement:
                length, nested = measure(node.if_block + node.else_block)
            elif type(node) is ast.QuantumGate and node.name.name in definitions:
                length, nested = measure_gate(node.name.name)
            else:
                continue
            count += length
            depth = max(depth, nested + 1)
            assert count <= 256 and depth <= 8, "OpenQASM 3 expansion exceeds its bounds"
        assert count <= 256, "OpenQASM 3 expansion exceeds its bounds"
        return count, depth

    def measure_gate(name):
        if name not in measured:
            assert name not in path and len(path) < 8, (
                "OpenQASM 3 gate definitions are too deeply nested"
            )
            path.add(name)
            measured[name] = measure(definitions[name].body)
            path.remove(name)
        return measured[name]

    for name in definitions:
        measure_gate(name)
    assert sum(size for size, _ in measured.values()) <= 4096, (
        "OpenQASM 3 gate definition expansion exceeds the total budget"
    )
    measure([node for node in program.statements if type(node) is not ast.QuantumGateDefinition])
    try:
        return convert(program)
    except (
        ConversionError,
        QiskitError,
        TypeError,
        ValueError,
        RecursionError,
        ArithmeticError,
    ) as exc:
        raise AssertionError("Could not import the OpenQASM 3 program") from exc


def register_layout(circuit):
    return (
        tuple(
            (reg.name, tuple(circuit.find_bit(bit).index for bit in reg)) for reg in circuit.qregs
        ),
        tuple(
            (reg.name, tuple(circuit.find_bit(bit).index for bit in reg)) for reg in circuit.cregs
        ),
    )


def read_condition(condition, positions, bits):
    assert type(condition) is tuple, "Expected bit or register equality in OpenQASM 3 branch"
    target, value = condition
    assert type(target) in (Clbit, ClassicalRegister), "Invalid branch operand"
    storage = (target,) if type(target) is Clbit else tuple(target)
    assert all(bit in positions for bit in storage), "Unknown branch operand"
    ordered = tuple(positions[bit] for bit in storage)
    return tuple(
        sum((assignment >> wire & 1) << offset for offset, wire in enumerate(ordered)) == value
        for assignment in range(1 << bits)
    )


def trace(circuit):
    width, bits = circuit.num_qubits, circuit.num_clbits
    assert 1 <= width <= 4 and 0 <= bits <= 4, "Incorrect OpenQASM circuit dimensions"
    remaining = 256

    def read(body, wires, classical, depth=0, definition=False):
        nonlocal remaining
        assert isinstance(body, QuantumCircuit), "Expected a circuit gate definition"
        assert depth <= 8, "Expanded OpenQASM operation depth exceeds eight"
        data = body._data
        intrinsic = data.copy_empty_like()
        assert data.num_qubits == len(wires) and data.num_clbits == len(classical), (
            "Incorrect instruction width"
        )
        assert np.isfinite(float(data.global_phase)), "Nonfinite circuit phase"
        remaining -= len(data)
        assert remaining >= 0, "Expanded OpenQASM instruction count exceeds 256"
        qmap = dict(zip(intrinsic.qubits, wires, strict=True))
        cmap = dict(zip(intrinsic.clbits, classical, strict=True))
        identity = Operator(np.eye(1 << width))
        action = identity
        events = []
        for item in data:
            op = native_operation(item, intrinsic)
            q = tuple(qmap[bit] for bit in item.qubits)
            c = tuple(cmap[bit] for bit in item.clbits)
            cls = op.base_class
            if cls is GlobalPhaseGate:
                assert np.isfinite(float(item.params[0])), "Nonfinite gate phase"
                continue
            if cls in (Measure, Reset, Barrier, IfElseOp):
                assert not definition or cls is Barrier, (
                    "Measurement or control flow in a unitary definition"
                )
                events.append(("unitary", action.data))
                action = identity
                if cls is IfElseOp:
                    table = read_condition(op.condition, cmap, bits)
                    paths = tuple(read(block, q, c, depth + 1) for block in op.blocks)
                    empty = (("unitary", identity.data),)
                    events.append(
                        ("branch", table, paths[0], paths[1] if len(paths) == 2 else empty)
                    )
                else:
                    events.append(
                        ("directive", item.name, tuple(sorted(q)) if cls is Barrier else q, c)
                    )
                continue
            assert not c and (isinstance(op, Gate) or type(op) is Instruction), (
                "Expected finite unitary gates and declared directives"
            )
            if not item.is_standard_gate() and type(op) is not UnitaryGate:
                try:
                    definition_value = op.definition
                except (QiskitError, TypeError, ValueError, ArithmeticError, RecursionError) as exc:
                    raise AssertionError("Invalid unitary gate definition") from exc
                nested = read(definition_value, q, (), depth + 1, definition=True)
                for event in nested:
                    if event[0] == "unitary":
                        action = action.compose(Operator(event[1]))
                    else:
                        events.extend((("unitary", action.data), event))
                        action = identity
            else:
                try:
                    matrix = item.matrix
                except (QiskitError, TypeError, ValueError, OverflowError) as exc:
                    raise AssertionError("Invalid gate matrix") from exc
                size = 1 << len(q)
                assert (
                    matrix is not None
                    and matrix.shape == (size, size)
                    and np.isfinite(matrix).all()
                ), "Invalid numeric gate dimensions"
                assert close(matrix.conj().T @ matrix, np.eye(size)), "Gate must be unitary"
                action = action.compose(Operator(matrix), qargs=q)
        events.append(("unitary", action.data))
        return tuple(events)

    return read(circuit, tuple(range(width)), tuple(range(bits)))


def compare_traces(actual, expected, seen=None):
    if seen is None:
        seen = set()
    key = (id(actual), id(expected))
    if key in seen:
        return
    seen.add(key)
    assert len(actual) == len(expected), "Incorrect OpenQASM directive placement"
    for given, wanted in zip(actual, expected, strict=True):
        assert given[0] == wanted[0], "Incorrect OpenQASM directive order"
        if wanted[0] == "unitary":
            assert equivalent(given[1], wanted[1]), "Incorrect full unitary action"
        elif wanted[0] == "branch":
            for truth, expected_truth in zip(given[1], wanted[1], strict=True):
                compare_traces(
                    given[2] if truth else given[3],
                    wanted[2] if expected_truth else wanted[3],
                    seen,
                )
        else:
            assert given == wanted, "Incorrect OpenQASM directive or wire placement"


def export_cases(dialect):
    bell = QuantumCircuit(2, 2)
    bell.h(0)
    bell.cx(0, 1)

    split = QuantumCircuit(
        QuantumRegister(1, "signal"),
        QuantumRegister(2, "pairq"),
        ClassicalRegister(2, "out"),
        ClassicalRegister(1, "flag"),
        global_phase=0.37,
    )
    block = QuantumCircuit(2, name="mix")
    block.rx(0.45, 0)
    block.cx(0, 1)
    split.append(block.to_gate(), [2, 0])
    split.barrier(0, 2)
    split.measure(2, 1)
    split.reset(0)
    split.rz(-0.6, 1)
    split.measure(0, 2)

    one = QuantumCircuit(1)
    one.rz(1.3, 0)
    one.ry(-0.55, 0)
    one.rx(0.9, 0)

    four = QuantumCircuit(4)
    four.swap(1, 3)
    four.cx(3, 0)
    four.cz(0, 2)

    reset = QuantumCircuit(2)
    reset.rx(-0.3, 1)
    reset.reset(1)
    reset.x(0)

    readout = QuantumCircuit(3, 3)
    readout.h(0)
    readout.measure(0, 2)
    readout.measure(1, 2)
    readout.measure(2, 0)
    cases = [bell, split, one, four, reset, readout]
    if dialect == 3:
        dynamic = QuantumCircuit(3, 2)
        dynamic.h(1)
        dynamic.measure(1, 0)
        with dynamic.if_test((dynamic.cregs[0], 1)) as otherwise:
            dynamic.x(2)
        with otherwise:
            dynamic.z(2)
        dynamic.measure(2, 1)
        cases.append(dynamic)
    return cases


def verify_export(candidate, dialect):
    parse_program = parse_qasm2 if dialect == 2 else parse_qasm3
    if dialect == 3 and (
        version("openqasm3") != "0.5.0" or version("qiskit-qasm3-import") != "0.5.0"
    ):
        raise RuntimeError("Expected pinned OpenQASM 3 parser and importer")
    for circuit in export_cases(dialect):
        layout = register_layout(circuit)
        dimensions = (circuit.num_qubits, circuit.num_clbits)
        expected = trace(circuit)
        answer = candidate(circuit)
        assert (circuit.num_qubits, circuit.num_clbits) == dimensions and (
            register_layout(circuit) == layout
        ), "The export changed the input register layout"
        compare_traces(trace(circuit), expected)
        parsed = parse_program(clean_program(answer, dialect))
        assert (parsed.num_qubits, parsed.num_clbits) == dimensions, "Incorrect OpenQASM wire count"
        assert register_layout(parsed) == layout, "Incorrect OpenQASM register mapping"
        compare_traces(trace(parsed), expected)


def verify_dag(dag, number):
    assert type(dag) is DAGCircuit, "Expected a DAGCircuit"
    assert dag.num_qubits() == 3 and dag.num_clbits() <= 3, "Incorrect DAG dimensions"
    circuit = dag_to_circuit(dag, copy_operations=False)
    qmap = {bit: idx for idx, bit in enumerate(circuit.qubits)}
    cmap = {bit: idx for idx, bit in enumerate(circuit.clbits)}
    items = [
        (item, tuple(qmap[bit] for bit in item.qubits), tuple(cmap[bit] for bit in item.clbits))
        for item in circuit.data
        if item.operation.base_class is not Barrier
    ]
    if number == 27:
        assert [(item.name, q, c) for item, q, c in items] == [
            ("h", (0,), ()),
            ("cx", (0, 1), ()),
            ("h", (0,), ()),
        ], "Incorrect DAG operation order"
        return
    prepared = QuantumCircuit(3)
    measurements = []
    for item, q, c in items:
        if item.operation.base_class is Measure:
            measurements.append((q, c))
            continue
        assert not measurements and 2 not in q and not c, "Incorrect Bell pair wires or gate order"
        prepared.append(item.operation, q)
    assert measurements in ([], [((0,), (0,))]), "Incorrect terminal Bell readout"
    complete = trace(prepared)[0][1]
    expected = np.array([1, 0, 0, 1, 0, 0, 0, 0]) / np.sqrt(2)
    assert equivalent(complete[:, 0], expected), "Incorrect Bell state"


def check(candidate):
    if version("qiskit") != "2.4.2":
        raise RuntimeError("Expected Qiskit 2.4.2 for circuit representations")
    assert REPRESENTATION_TASK in (26, 27, 85, 94), "Unknown circuit representation task"
    if REPRESENTATION_TASK in (26, 27):
        verify_dag(candidate(), REPRESENTATION_TASK)
    else:
        verify_export(candidate, 2 if REPRESENTATION_TASK == 85 else 3)
