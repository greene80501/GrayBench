"""Layout-aware SWAP routing check for a declared Qiskit circuit domain."""

TRACK = "qhe148-logical-routing-graph-v1"
REQUIREMENT = (
    "Route the supplied Qiskit 2.4.2 QuantumCircuit qc using coupling_edges, "
    "a list of ordered pairs [source, destination] of physical qubit indices. "
    "There are two through seven qubits, numbered by their index in qc.qubits; "
    "the map is connected when directions are ignored. The input has at most 16 "
    "operations, no classical bits, and only standard H, X, S, SX, RX, RY, RZ, CX, CZ "
    "and CP gates with finite numeric parameters. Input circuits have no SWAPs. "
    "Return a QuantumCircuit of the same width with at most 256 operations and "
    "no classical bits or unbound parameters. Start with identity placement. "
    "The only added operations are standard SWAP gates on linked physical qubits. "
    "Each SWAP exchanges the logical qubits at its ends. Each CX must use a directed "
    "edge from physical control to target. SWAP, CZ and CP may use an edge in either "
    "direction. Preserve every original gate and its parameters on the mapped logical "
    "qubits. Gates on disjoint logical wires may be reordered; preserve order on "
    "each logical wire. Either operand order is accepted for CZ and CP. "
    "The judge infers the final placement from the emitted operations, ignoring layout "
    "metadata. No final permutation restoration or minimization is required. "
    "The routed operator in this inferred layout must preserve all matrix entries "
    "and the original global phase at absolute tolerance 1e-10 and zero relative "
    "tolerance. Use the registered Qiskit graph interface and declared run limits."
)

CHECK = """def check(candidate):
    from collections import deque
    from importlib.metadata import version
    from math import isfinite

    import numpy as np
    from qiskit import QuantumCircuit, QuantumRegister
    from qiskit.circuit import Gate, ParameterExpression
    from qiskit.circuit.library import (
        CPhaseGate, CXGate, CZGate, HGate, RXGate, RYGate, RZGate,
        SGate, SXGate, SwapGate, XGate,
    )
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Operator

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for Task 148 circuit operators')

    symmetric = (CZGate, CPhaseGate)
    original_gates = (HGate, XGate, SGate, SXGate, RXGate, RYGate, RZGate, CXGate, *symmetric)

    def signature(operation, logical):
        cls = operation.base_class
        assert cls in original_gates, 'Unsupported routing gate'
        try:
            params = tuple(
                value.numeric() if isinstance(value, ParameterExpression) else value
                for value in operation.params
            )
            valid = all(type(p) in (int, float) and isfinite(p) for p in params)
        except (TypeError, ValueError, OverflowError) as error:
            raise AssertionError('Nonfinite or nonnumeric routing parameter') from error
        assert valid, 'Nonfinite or nonnumeric routing parameter'
        if cls in symmetric:
            logical = tuple(sorted(logical))
        return cls, operation.name, logical, params

    def line(width):
        return [(a, b) for i in range(width - 1) for a, b in ((i, i + 1), (i + 1, i))]

    reverse_cx = QuantumCircuit(2)
    reverse_cx.cx(1, 0)
    spectator = QuantumCircuit(5)
    spectator.x(4)
    local_order = QuantumCircuit(3)
    local_order.h(0)
    local_order.x(0)
    local_order.rz(-0.47, 2)
    along_line = QuantumCircuit(5, global_phase=0.26)
    along_line.h(0)
    along_line.cx(0, 4)
    along_line.rz(0.21, 4)
    along_line.x(3)
    along_line.cz(2, 0)
    along_line.ry(0.53, 1)
    along_line.cp(-0.61, 3, 4)
    one_way = QuantumCircuit(4, global_phase=-0.4)
    one_way.cx(0, 3)
    one_way.rx(-0.19, 0)
    one_way.cx(3, 0)
    one_way.s(2)
    one_way.cz(3, 2)
    ring = QuantumCircuit(4)
    ring.sx(0)
    ring.h(2)
    ring.cx(0, 2)
    ring.cp(0.6, 1, 3)
    ring.cx(2, 3)
    star = QuantumCircuit(6)
    star.x(5)
    star.cx(5, 0)
    star.cp(-0.3, 0, 4)
    star.ry(0.57, 1)
    star.cx(4, 3)
    first, second = QuantumRegister(2, 'a'), QuantumRegister(3, 'b')
    split = QuantumCircuit(second, first)
    split.h(first[1])
    split.cx(first[1], second[0])
    split.cp(0.12, second[2], first[0])
    split.rz(0.37, first[1])
    wide = QuantumCircuit(7, global_phase=0.31)
    wide.h(0)
    wide.sx(6)
    wide.cx(6, 0)
    wide.ry(0.13, 4)
    wide.cx(4, 1)
    wide.cz(2, 5)
    wide.cp(-0.81, 0, 3)
    capacity = QuantumCircuit(7, global_phase=-0.38)
    for control, target in ((0, 6), (6, 0)) * 8:
        capacity.cx(control, target)
    cycle = [(0, 1), (1, 2), (2, 3), (3, 0)]
    cases = (
        ('empty', QuantumCircuit(2, global_phase=0.19), [(0, 1)]),
        ('reverse-direction', reverse_cx, [(0, 1)]),
        ('spectator', spectator, line(5)),
        ('wire-order', local_order, line(3)),
        ('bidirectional-line', along_line, line(5)),
        ('mixed-directions', one_way, [(1, 0), (1, 2), (3, 2)]),
        ('ring', ring, cycle + [(b, a) for a, b in cycle]),
        ('star', star, [(0, 2), (2, 1), (2, 3), (4, 2), (2, 5)]),
        ('split-registers', split, line(5)),
        ('wide', wide, [(i + 1, i) for i in range(6)] + [(1, 5), (3, 6)]),
        ('capacity', capacity, [(i + 1, i) for i in range(6)]),
    )

    for name, source, edges in cases:
        width = source.num_qubits
        original_matrix = Operator.from_circuit(source, ignore_set_layout=True).data.copy()
        directed = set(edges)
        linked = {frozenset(edge) for edge in edges}
        gates = []
        pending = [deque() for _ in range(width)]
        for index, item in enumerate(source.data):
            logical = tuple(source.find_bit(bit).index for bit in item.qubits)
            gates.append(signature(item.operation, logical))
            for wire in logical:
                pending[wire].append(index)

        routed = candidate(source, [list(edge) for edge in edges])
        assert isinstance(routed, QuantumCircuit), f'Expected a QuantumCircuit at {name}'
        packed = routed._data
        # Match the intrinsic bit order the SDK uses for operator conversion.
        # The graph also preserves the public lookup cache, for a different purpose.
        intrinsic = packed.copy_empty_like()
        assert intrinsic.num_qubits == width, f'Incorrect circuit width at {name}'
        assert intrinsic.num_clbits == 0, f'Unexpected classical bits at {name}'
        bit_positions = {bit: index for index, bit in enumerate(intrinsic.qubits)}
        assert not routed.parameters, f'Unbound circuit parameters at {name}'
        assert len(packed) <= 256, f'Too many routing operations at {name}'
        physical_to_logical = list(range(width))
        for item in packed:
            operation = item.operation
            assert isinstance(operation, Gate), f'Unexpected non-gate instruction at {name}'
            assert all(bit in bit_positions for bit in item.qubits), (
                f'Unknown intrinsic operand at {name}'
            )
            wires = tuple(bit_positions[bit] for bit in item.qubits)
            assert len(wires) in (1, 2) and len(set(wires)) == len(wires) and not item.clbits, (
                f'Invalid physical operands at {name}'
            )
            if len(wires) == 2:
                assert frozenset(wires) in linked, f'Missing coupling edge at {name}'
                if operation.base_class is CXGate:
                    assert wires in directed, f'Wrong CX direction at {name}'
            if operation.base_class is SwapGate:
                assert len(wires) == 2 and not operation.params, f'Invalid SWAP at {name}'
                a, b = wires
                physical_to_logical[a], physical_to_logical[b] = (
                    physical_to_logical[b], physical_to_logical[a]
                )
                continue
            logical = tuple(physical_to_logical[wire] for wire in wires)
            assert all(pending[wire] for wire in logical), f'Unexpected logical gate at {name}'
            index = pending[logical[0]][0]
            assert all(pending[wire][0] == index for wire in logical) and (
                signature(operation, logical) == gates[index]
            ), f'Changed logical gate, parameters or order at {name}'
            for wire in logical:
                pending[wire].popleft()
        assert not any(pending), f'Original gates omitted at {name}'

        # Each output row is indexed by the physical position of every logical bit.
        # The starting placement is identity, so input columns require no remapping.
        physical_rows = [
            sum(((basis >> logical) & 1) << physical
                for physical, logical in enumerate(physical_to_logical))
            for basis in range(2**width)
        ]
        try:
            actual = np.asarray(Operator.from_circuit(routed, ignore_set_layout=True).data)
        except (QiskitError, TypeError, ValueError, OverflowError) as error:
            raise AssertionError(f'Could not construct routed operator at {name}') from error
        assert actual.shape == original_matrix.shape and np.isfinite(actual).all(), (
            f'Invalid routed operator at {name}'
        )
        assert np.allclose(actual[physical_rows, :], original_matrix, atol=1e-10, rtol=0), (
            f'Incorrect logical operator at {name}'
        )
"""
