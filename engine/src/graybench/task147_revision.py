"""Public controlled-Y contract and independently composed operator check."""

TRACK = "qhe147-controlled-y-graph-v1"
REQUIREMENT = (
    "Given a Qiskit 2.4.2 QuantumCircuit qc on five through seven qubits, with "
    "numeric unitary operations, no classical bits and no unbound parameters, "
    "return a QuantumCircuit on exactly the same qubits. It must implement the "
    "original input action followed by a Pauli Y on qubit 4 when qubits 0, 1, "
    "2 and 3 are all 1. The added operation otherwise acts as identity. Use "
    "Qiskit's computational-basis order with qubit 0 least significant. For "
    "active controls, the added operation maps target |0> to i|1> and |1> to "
    "-i|0>. Preserve the full operator, including the original global phase. "
    "After conversion with qiskit.quantum_info.Operator, every entry must match "
    "at absolute tolerance 1e-10 and zero relative tolerance. In-place editing, "
    "copied results and any equivalent decomposition are allowed. The result "
    "must have no classical bits or unbound parameters and fit within the "
    "registered Qiskit graph interface and run resource limits. Different "
    "widths and circuits may be supplied repeatedly in the same session."
)

CHECK = """def check(candidate):
    from importlib.metadata import version

    import numpy as np
    from qiskit import QuantumCircuit, QuantumRegister
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Operator

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for Task 147 circuit operators')

    historical = QuantumCircuit(6)
    historical.h([0, 4, 5])
    spectator = QuantumCircuit(6)
    spectator.x(5)
    noncommuting = QuantumCircuit(5)
    noncommuting.h(4)
    noncommuting.rz(0.413, 4)
    noncommuting.cx(4, 1)
    wide = QuantumCircuit(7)
    wide.h(6)
    wide.cx(6, 2)
    wide.swap(0, 5)
    wide.global_phase = 0.27
    reverse = QuantumCircuit(7)
    reverse.rx(-0.39, 3)
    reverse.cx(1, 6)
    reverse.sdg(4)
    front = QuantumRegister(2, 'front')
    back = QuantumRegister(4, 'back')
    split = QuantumCircuit(front, back)
    split.x(front[1])
    split.cx(back[1], front[0])
    split.ry(0.2, back[2])
    split.global_phase = 0.52
    cases = (
        ('pinned-input', historical),
        ('spectator-x', spectator),
        ('noncommuting', noncommuting),
        ('wide-mapping', wide),
        ('minimum-width-identity', QuantumCircuit(5)),
        ('wide-repeated', reverse),
        ('split-registers', split),
        ('maximum-width-identity', QuantumCircuit(7)),
    )
    for name, circuit in cases:
        width = circuit.num_qubits
        original = np.asarray(Operator(circuit).data)
        expected = original.copy()
        # Left multiplication by the controlled Y permutes only rows whose
        # four control bits are all set. Read every row from the unedited input.
        for row in range(0b1111, 1 << width, 1 << 4):
            expected[row ^ (1 << 4)] = (-1j if row & (1 << 4) else 1j) * original[row]
        actual = candidate(circuit)
        assert isinstance(actual, QuantumCircuit), f'Expected a QuantumCircuit at {name}'
        assert actual.num_qubits == width, f'Incorrect circuit width at {name}'
        assert actual.num_clbits == 0, f'Classical bits at {name}'
        assert not actual.parameters, f'Unbound parameters at {name}'
        try:
            matrix = np.asarray(Operator(actual).data)
        except (QiskitError, TypeError, ValueError, OverflowError) as error:
            raise AssertionError(f'Circuit does not define a unitary operator at {name}') from error
        assert matrix.shape == expected.shape, f'Incorrect operator shape at {name}'
        assert np.isfinite(matrix).all(), f'Nonfinite operator at {name}'
        assert np.allclose(matrix, expected, atol=1e-10, rtol=0), (
            f'Incorrect controlled-Y action at {name}'
        )
"""
