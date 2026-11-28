"""Trusted circuit actions and measurement checks for the dynamic task payload."""

import operator
from importlib.metadata import version
from typing import NamedTuple

import numpy as np
from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
from qiskit.circuit import Barrier, Clbit, Gate, IfElseOp, Instruction, Measure
from qiskit.circuit.classical import expr, types
from qiskit.circuit.library import (
    C3SXGate,
    CCXGate,
    CXGate,
    GlobalPhaseGate,
    HGate,
    RXGate,
    RYGate,
    RZGate,
    SGate,
    SwapGate,
    XGate,
    ZGate,
)
from qiskit.exceptions import QiskitError
from qiskit.quantum_info import Operator

from graybench.graph_control_flow import native_operation

DYNAMIC_TASK = None


class Unitary(NamedTuple):
    wires: tuple
    matrix: np.ndarray


class Measurement(NamedTuple):
    qubit: int
    bit: int


class Branch(NamedTuple):
    table: tuple
    yes: tuple
    no: tuple


def close(left, right):
    return np.allclose(left, right, atol=1e-10, rtol=0)


def equivalent(actual, wanted):
    overlap = np.vdot(wanted, actual)
    return abs(overlap) > 0 and close(actual, wanted * (overlap / abs(overlap)))


BINARY = {
    expr.Binary.Op.LOGIC_AND: lambda a, b: bool(a) and bool(b),
    expr.Binary.Op.LOGIC_OR: lambda a, b: bool(a) or bool(b),
    expr.Binary.Op.BIT_AND: operator.and_,
    expr.Binary.Op.BIT_OR: operator.or_,
    expr.Binary.Op.BIT_XOR: operator.xor,
    expr.Binary.Op.EQUAL: operator.eq,
    expr.Binary.Op.NOT_EQUAL: operator.ne,
    expr.Binary.Op.LESS: operator.lt,
    expr.Binary.Op.LESS_EQUAL: operator.le,
    expr.Binary.Op.GREATER: operator.gt,
    expr.Binary.Op.GREATER_EQUAL: operator.ge,
}


def bit_reader(target, positions):
    bits = tuple(target) if type(target) is ClassicalRegister else (target,)
    assert all(type(bit) is Clbit and bit in positions for bit in bits), (
        "Condition reads outside its attached classical operands"
    )
    indices = tuple(positions[bit] for bit in bits)
    return lambda value: sum((value >> wire & 1) << i for i, wire in enumerate(indices))


def normalize_classical(kind):
    if type(kind) is types.Bool:
        return bool
    assert type(kind) is types.Uint and 1 <= kind.width <= 64, (
        "Expected a Boolean or bounded unsigned integer expression"
    )
    mask = (1 << kind.width) - 1
    return lambda value: int(value) & mask


def compile_expression(node, positions, budget):
    budget[0] -= 1
    assert budget[0] >= 0, "Classical expression exceeds 128 nodes"
    normalize = normalize_classical(node.type)
    if type(node) is expr.Var:
        read = bit_reader(node.var, positions)
        return lambda value: normalize(read(value))
    if type(node) is expr.Value:
        assert type(node.value) in (bool, int) and node.value >= 0, "Invalid classical literal"
        value = normalize(node.value)
        assert value == node.value, "Classical literal exceeds its declared width"
        return lambda _: value
    if type(node) in (expr.Cast, expr.Unary):
        operand = compile_expression(node.operand, positions, budget)
        if type(node) is expr.Cast:
            return lambda value: normalize(operand(value))
        if node.op is expr.Unary.Op.LOGIC_NOT:
            return lambda value: not operand(value)
        if node.op is expr.Unary.Op.BIT_NOT:
            if type(node.type) is types.Bool:
                return lambda value: not operand(value)
            return lambda value: normalize(~operand(value))
    if type(node) is expr.Binary:
        left = compile_expression(node.left, positions, budget)
        right = compile_expression(node.right, positions, budget)
        if node.op in BINARY:
            action = BINARY[node.op]
            return lambda value: normalize(action(left(value), right(value)))
        if node.op in (expr.Binary.Op.SHIFT_LEFT, expr.Binary.Op.SHIFT_RIGHT):
            assert type(node.type) is types.Uint, "Expected an unsigned shift result"
            shift = operator.lshift if node.op is expr.Binary.Op.SHIFT_LEFT else operator.rshift

            def shifted(value):
                offset = right(value)
                return 0 if offset >= node.type.width else normalize(shift(left(value), offset))

            return shifted
    if type(node) is expr.Index:
        assert type(node.target.type) is types.Uint, "Expected unsigned indexing target"
        target = compile_expression(node.target, positions, budget)
        index = compile_expression(node.index, positions, budget)

        def bit(value):
            offset = index(value)
            assert 0 <= offset < node.target.type.width, "Classical bit index is out of range"
            return normalize(target(value) >> offset & 1)

        return bit
    raise AssertionError("Unsupported classical condition")


def condition_table(condition, positions, bits):
    if type(condition) is tuple:
        target, expected = condition
        read = bit_reader(target, positions)
        width = len(target) if type(target) is ClassicalRegister else 1
        assert type(expected) in (bool, int) and 0 <= expected < 1 << width, (
            "Invalid classical equality value"
        )
        return tuple(read(value) == expected for value in range(1 << bits))
    assert isinstance(condition, expr.Expr) and type(condition.type) is types.Bool, (
        "Expected a Boolean condition"
    )
    read = compile_expression(condition, positions, [128])
    return tuple(bool(read(value)) for value in range(1 << bits))


def circuit_data(circuit, wires, bits):
    assert isinstance(circuit, QuantumCircuit), "Expected a QuantumCircuit"
    _ = circuit.data
    data = circuit._data
    assert data.num_qubits == len(wires) and data.num_clbits == len(bits), (
        "Incorrect quantum or classical width"
    )
    assert not QuantumCircuit._from_circuit_data(data).num_parameters, "Unbound parameters"
    assert np.isfinite(float(data.global_phase)), "Nonfinite global phase"
    intrinsic = data.copy_empty_like()
    qmap = dict(zip(intrinsic.qubits, wires, strict=True))
    cmap = dict(zip(intrinsic.clbits, bits, strict=True))
    return data, intrinsic, qmap, cmap


def decode(circuit, width, clbits, *, start=0):
    remaining = 256

    def read(body, wires, bits, *, depth=0, offset=0, branch=False):
        nonlocal remaining
        assert depth <= 8, "Circuit definitions or branches exceed eight levels"
        data, intrinsic, qmap, cmap = circuit_data(body, wires, bits)
        remaining -= len(data)
        assert remaining >= 0, "Circuit instructions exceed 256"
        result = []
        for item in list(data)[offset:]:
            try:
                op = native_operation(item, intrinsic)
            except (QiskitError, ValueError, TypeError) as exc:
                raise AssertionError("Invalid circuit instruction") from exc
            q = tuple(qmap[bit] for bit in item.qubits)
            c = tuple(cmap[bit] for bit in item.clbits)
            assert len(set(q)) == len(q) and len(set(c)) == len(c), "Repeated circuit operand"
            if op.base_class is Barrier:
                continue
            if op.base_class is GlobalPhaseGate:
                assert np.isfinite(float(item.params[0])), "Nonfinite global phase"
                continue
            if op.base_class is Measure:
                assert not branch and len(q) == len(c) == 1 and not item.params, (
                    "Unsupported measurement operands or placement"
                )
                result.append(Measurement(q[0], c[0]))
                continue
            if type(op) is IfElseOp:
                table = condition_table(op.condition, cmap, clbits)
                assert len(item.params) in (1, 2), "Invalid conditional branch count"
                blocks = [read(block, q, c, depth=depth + 1, branch=True) for block in item.params]
                result.append(Branch(table, blocks[0], blocks[1] if len(blocks) == 2 else ()))
                continue
            assert (
                not c
                and op.num_qubits == len(q)
                and (isinstance(op, Gate) or type(op) is Instruction)
            ), "Expected a numeric unitary gate"
            try:
                matrix = item.matrix
            except (QiskitError, TypeError, ValueError, OverflowError) as exc:
                raise AssertionError("Invalid gate matrix") from exc
            if matrix is None:
                inner = read(op.definition, q, (), depth=depth + 1, branch=True)
                assert all(type(node) is Unitary for node in inner), (
                    "Unitary definitions cannot contain conditional operations"
                )
                result.extend(inner)
                continue
            dimension = 1 << len(q)
            assert (
                matrix.shape == (dimension, dimension)
                and np.isfinite(matrix).all()
                and close(matrix.conj().T @ matrix, np.eye(dimension))
            ), "Expected a finite unitary matrix"
            result.append(Unitary(q, matrix))
        return tuple(result)

    return read(circuit, tuple(range(width)), tuple(range(clbits)), offset=start)


def selected(items, value):
    for item in items:
        if type(item) is Branch:
            yield from selected(item.yes if item.table[value] else item.no, value)
        else:
            yield item


def action(items, wires):
    indices = {wire: index for index, wire in enumerate(wires)}
    result = Operator(np.eye(1 << len(wires)))
    for item in items:
        assert type(item) is Unitary and all(wire in indices for wire in item.wires), (
            "Invalid operation or wire in a unitary segment"
        )
        result = result.compose(Operator(item.matrix), qargs=[indices[q] for q in item.wires])
    return result.data


def frozen_prefix(circuit, width, clbits, length):
    data, intrinsic, qmap, cmap = circuit_data(circuit, range(width), range(clbits))
    assert len(data) >= length, "Input circuit prefix was removed"
    registers = (
        tuple((type(reg), reg.name, tuple(qmap[bit] for bit in reg)) for reg in intrinsic.qregs),
        tuple((type(reg), reg.name, tuple(cmap[bit] for bit in reg)) for reg in intrinsic.cregs),
    )
    items = tuple(
        (
            item.operation.base_class,
            item.name,
            item.label,
            tuple(item.params),
            tuple(qmap[bit] for bit in item.qubits),
            tuple(cmap[bit] for bit in item.clbits),
        )
        for item in list(data)[:length]
    )
    return registers, data.global_phase, items


def input_circuit(width, bits, split):
    if split:
        circuit = QuantumCircuit(
            QuantumRegister(width - 1, "left"),
            QuantumRegister(1, "right"),
            ClassicalRegister(1, "flag"),
            ClassicalRegister(bits - 1, "readout"),
            global_phase=0.37,
        )
    else:
        circuit = QuantumCircuit(width, bits)
    circuit.h(width - 1)
    circuit.rz(0.3, 0)
    circuit.measure(width - 1, bits - 1)
    circuit.barrier()
    return circuit


def appended(candidate, circuit, width, bits, *args):
    length = len(circuit._data)
    before = frozen_prefix(circuit, width, bits, length)
    assert candidate(circuit, *args) is None, "Expected in-place editing and a None return"
    assert frozen_prefix(circuit, width, bits, length) == before, (
        "Input registers or instruction prefix changed"
    )
    return decode(circuit, width, bits, start=length)


def verify_teleportation(candidate):
    composite = QuantumCircuit(1)
    composite.rx(0.23, 0)
    composite.rz(-0.81, 0)
    cases = (
        [],
        [XGate()],
        [HGate()],
        [HGate(), SGate()],
        [composite.to_instruction()],
        [RYGate(-0.43), RXGate(1.13), RZGate(0.67)],
    )
    for gates in cases:
        prep = QuantumCircuit(1)
        for gate in gates:
            prep.append(gate, [0])
        expected = Operator(prep).data
        items = decode(candidate(list(gates)), 3, 3)
        assert items and items[-1] == Measurement(2, 2), "Incorrect receiver measurement operand"
        first = next((i for i, item in enumerate(items) if type(item) is Measurement), len(items))
        required = (Measurement(0, 0), Measurement(1, 1))
        pair = items[first : first + 2]
        assert pair in (required, required[::-1]), "Incorrect sender or ancillary measurement"
        seen_sender_ancilla = False
        sender = np.eye(2)
        prepared_sender = equivalent(sender, expected)
        for item in items[:first]:
            assert type(item) is Unitary, "Expected unitary preparation before measurements"
            wires = set(item.wires)
            assert not {0, 2} <= wires, "Quantum gate connects sender and receiver"
            assert not (seen_sender_ancilla and {1, 2} <= wires), (
                "Resource interactions must precede sender and ancilla coupling"
            )
            if not seen_sender_ancilla and wires == {0}:
                sender = item.matrix @ sender
                prepared_sender |= equivalent(sender, expected)
            seen_sender_ancilla |= {0, 1} <= wires
        assert prepared_sender, "Missing supplied data preparation on the sender"
        correction = items[first + 2 : -1]
        assert any(type(item) is Branch for item in correction), "Missing dynamic correction"
        prefix = action(items[:first], (0, 1, 2))
        for memory in range(4):
            fix = action(selected(correction, memory), (2,))
            transfer = fix @ prefix[[memory, memory + 4], :2]
            assert equivalent(transfer, expected / 2), (
                f"Incorrect teleportation channel at {memory}"
            )


def verify_conditional_gate(candidate):
    cases = (
        (2, 3, CXGate(), (0, 1), (0, 2), False),
        (4, 4, CCXGate(), (3, 1, 0), (3, 1, 0), True),
        (4, 1, RYGate(0.83), (2,), (0,), False),
        (3, 5, SwapGate(), (0, 2), (4, 1), False),
        (2, 3, RXGate(-0.41), (1,), (), True),
        (1, 2, ZGate(), (0,), (0, 1), False),
        (4, 4, C3SXGate(), (3, 0, 2, 1), (2, 0), True),
    )
    for width, bits, gate, wires, controls, split in cases:
        circuit = input_circuit(width, bits, split)
        zero = np.eye(1 << width)
        active = action((Unitary(wires, Operator(gate).data),), tuple(range(width)))
        suffix = appended(
            candidate,
            circuit,
            width,
            bits,
            gate,
            list(wires),
            list(controls),
        )
        assert not controls or any(type(item) is Branch for item in suffix), (
            "Expected an IfElseOp for a nonempty classical condition"
        )
        for memory in range(1 << bits):
            expected = active if all(memory >> bit & 1 for bit in controls) else zero
            assert equivalent(action(selected(suffix, memory), tuple(range(width))), expected), (
                f"Incorrect conditional gate action at classical assignment {memory}"
            )


def verify_x_measurement(candidate):
    expected = np.array([[[1, 1], [1, 1]], [[1, -1], [-1, 1]]]) / 2
    for width, bits, qubit, clbit, split in (
        (3, 2, 1, 0, False),
        (2, 3, 0, 2, True),
        (4, 3, 3, 1, False),
        (1, 1, 0, 0, False),
        (3, 4, 2, 3, True),
        (3, 2, 0, 1, False),
    ):
        circuit = input_circuit(width, bits, split)
        suffix = appended(candidate, circuit, width, bits, qubit, clbit)
        assert suffix and suffix[-1] == Measurement(qubit, clbit), (
            "Incorrect X-basis measurement operand"
        )
        rotation = action(suffix[:-1], (qubit,))
        for row, projector in zip(rotation, expected, strict=True):
            assert close(np.outer(row.conj(), row), projector), (
                "Incorrect X-basis measurement projector"
            )


def check(candidate):
    if version("qiskit") != "2.4.2":
        raise RuntimeError("Expected Qiskit 2.4.2 for dynamic measurement checks")
    if DYNAMIC_TASK == 51:
        verify_teleportation(candidate)
    elif DYNAMIC_TASK == 72:
        verify_conditional_gate(candidate)
    elif DYNAMIC_TASK == 73:
        verify_x_measurement(candidate)
    else:
        circuit = candidate()
        items = decode(circuit, 1, 1)
        if DYNAMIC_TASK == 61:
            _, intrinsic, _, _ = circuit_data(circuit, (0,), (0,))
            assert len(intrinsic.qregs) == len(intrinsic.cregs) == 1 and (
                isinstance(intrinsic.qregs[0], QuantumRegister)
                and isinstance(intrinsic.cregs[0], ClassicalRegister)
                and len(intrinsic.qregs[0]) == len(intrinsic.cregs[0]) == 1
            ), "Expected one one-bit quantum and classical register"
            assert len(circuit._data) == 1 and items == (Measurement(0, 0),), (
                "Expected a single measurement instruction"
            )
        else:
            assert len(items) >= 4 and items[-3] == items[-1] == Measurement(0, 0), (
                "Expected the two required measurements"
            )
            branch = items[-2]
            assert type(branch) is Branch, "Expected an IfElseOp between measurements"
            assert equivalent(action(items[:-3], (0,)), Operator(HGate()).data), (
                "Incorrect Hadamard preparation action"
            )
            for value, gate in enumerate((XGate(), ZGate())):
                assert equivalent(action(selected((branch,), value), (0,)), Operator(gate).data), (
                    f"Incorrect conditional gate action for outcome {value}"
                )
