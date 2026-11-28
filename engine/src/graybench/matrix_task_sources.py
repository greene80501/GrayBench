"""Exact source bytes for explicitly revised matrix-semantics tasks."""

QFT_IMPORTS = (
    "from qiskit.circuit.library import QFT\n"
    "from qiskit import QuantumCircuit\n"
    "from qiskit.quantum_info import Operator\n"
)
QFT_TEST = (
    "def check(candidate):\n"
    "    from qiskit.circuit.library import QFT\n"
    "    from qiskit import QuantumCircuit\n"
    "    from qiskit.quantum_info import Operator\n"
    "\n"
    "    # Test multiple values of n\n"
    "    for n in [1, 2, 3, 5, 8, 10]:\n"
    "        candidate_circ = candidate(n)\n"
    "\n"
    "        # Ensure the result is a QuantumCircuit\n"
    '        assert isinstance(candidate_circ, QuantumCircuit), "Returned '
    'object is not a QuantumCircuit"\n'
    "\n"
    "        # Ensure the circuit has the correct number of qubits\n"
    '        assert candidate_circ.num_qubits == n, f"Expected {n} qubits, but '
    'got {candidate_circ.num_qubits}"\n'
    "\n"
    "        # Verify that the returned circuit is equivalent to the expected "
    "inverse QFT circuit\n"
    "        candidate_op = Operator(candidate_circ)\n"
    "        test_circ = QFT(n, approximation_degree=0, inverse=True)\n"
    "        test_op = Operator(test_circ)\n"
    "\n"
    "        assert test_op.equiv(candidate_op), \"The circuit doesn't match the "
    'expected inverse QFT circuit"\n'
    "\n"
    "    # Edge case: n=0 (should raise an error or return an empty circuit)\n"
    "    try:\n"
    "        candidate_circ = candidate(0)\n"
    '        assert candidate_circ.num_qubits == 0, "For n=0, circuit should '
    'have 0 qubits"\n'
    "    except Exception:\n"
    "        pass  # Allow exception if function correctly handles invalid "
    "input\n"
)

MCY_HEADER = (
    "from qiskit import QuantumCircuit\n"
    "from qiskit.circuit.library import YGate\n"
    "def mcy(qc: QuantumCircuit) -> QuantumCircuit:\n"
)
MCY_REQUIREMENT = "Add a multi-controlled-Y operation to qubit 4, controlled by qubits 0-3."
MCY_TEST = (
    "from qiskit.quantum_info import Operator\n\n"
    "def check(candidate):\n"
    "    expected = QuantumCircuit(6)\n"
    "    expected.h([0, 4, 5])\n"
    "    mcy_gate = YGate().control(num_ctrl_qubits=4)\n"
    "    expected.append(mcy_gate, range(5))\n\n"
    "    solution = QuantumCircuit(6)\n"
    "    solution.h([0, 4, 5])\n"
    "    solution = candidate(solution)\n"
    '    assert Operator(solution) == Operator(expected), "Operators are not equivalent"\n'
)

ROUTING_HEADER = (
    "from qiskit import QuantumCircuit\n"
    "from qiskit.transpiler.passes import BasicSwap\n"
    "from qiskit.converters import circuit_to_dag, dag_to_circuit\n"
    "from qiskit_ibm_runtime import IBMBackend\n"
)
ROUTING_REQUEST = (
    "Add SWAPs to route `qc` for the `backend` object's coupling map, "
    "but don't transform any gates."
)
ROUTING_TEST = (
    "def check(candidate):\n"
    "    from qiskit_ibm_runtime.fake_provider import FakeKyiv\n"
    "    from qiskit.circuit.random import random_circuit\n"
    "    from qiskit.transpiler.passes import CheckMap\n"
    "    backend = FakeKyiv()\n"
    "    for _ in range(3):\n"
    "        qc = random_circuit(5,5)\n"
    "        original_ops = qc.count_ops()\n"
    '        original_ops.pop("swap", None)\n\n'
    "        mapped_qc = candidate(qc, backend)\n\n"
    "        check_map = CheckMap(coupling_map=backend.coupling_map)\n"
    "        dag = circuit_to_dag(mapped_qc)\n"
    "        check_map.run(dag)\n"
    '        assert check_map.property_set["is_swap_mapped"], "Unexpected result value"\n\n'
    "        mapped_ops = mapped_qc.count_ops()\n"
    '        mapped_ops.pop("swap", None)\n\n'
    "        # We convert to set for comparison to ignore dictionary ordering\n"
    '        assert set(original_ops.items()) == set(mapped_ops.items()), "Sets do not match"\n'
)

CLIFFORD_IMPORTS = (
    "from qiskit import QuantumCircuit\nfrom qiskit.quantum_info import random_clifford, Operator\n"
)
CLIFFORD_PROMPT = (
    "Given a clifford circuit return a list of n random clifford circuits which are equivalent "
    "to the given circuit up to a relative and absolute tolerance of 0.4."
)
CLIFFORD_TEST = (
    "def check(candidate):\n"
    "    from qiskit.quantum_info import Clifford\n"
    "    qc_comp = random_clifford(5).to_circuit()\n"
    "    op_comp = Operator(qc_comp)\n"
    "    can_circ_list = candidate(qc_comp, 10)\n"
    "    for item in can_circ_list:\n"
    "        assert Operator(item).equiv(op_comp, rtol = 0.4, atol = 0.4), "
    '"Quantum states or operators are not equivalent"\n'
    "        try:\n"
    "            Clifford(item)\n"
    "        except Exception as err:\n"
    '            raise AssertionError("The circuit is not a Clifford circuit.") from err\n'
)

SOURCE_RECORDS = {
    (110, "normal"): {
        "digest": "da6ad9bb17b1f7437d7b709e9905b6e8e7fa82c282b76bd25466e89f3cc337d1",
        "normal_header": "from qiskit import QuantumCircuit\n"
        "def equivalent_clifford_circuit(circuit: QuantumCircuit, n: int) -> list:\n",
        "prompt": CLIFFORD_IMPORTS
        + "def equivalent_clifford_circuit(circuit: QuantumCircuit,n: int)->list:\n"
        + '    """ '
        + CLIFFORD_PROMPT
        + '\n    """',
        "test": CLIFFORD_TEST,
    },
    (110, "hard"): {
        "digest": "7ff2acaded27c33c081fa11fd44fa7ec3b9413b77cc17e1c6eba28f2ee05dbe1",
        "prompt": CLIFFORD_PROMPT
        + "\nYou must implement this using a function named `equivalent_clifford_circuit` "
        "with the following arguments: circuit, n.",
        "test": CLIFFORD_IMPORTS + CLIFFORD_TEST + "\ncheck(equivalent_clifford_circuit)",
    },
    (148, "normal"): {
        "digest": "91c6e0051a2df0df3af2e6ab86dc3279ddcefbf6aa996235e710c2fc5263bbba",
        "prompt": ROUTING_HEADER + "def swap_map(qc: QuantumCircuit, backend: IBMBackend) "
        "-> QuantumCircuit:\n" + '    """ ' + ROUTING_REQUEST + '\n    """',
        "test": ROUTING_TEST,
    },
    (148, "hard"): {
        "digest": "4db2a07702a22cfbe5c399e2d30605688021589b314379c27a9dddee1772c41c",
        "prompt": ROUTING_REQUEST + "\nYou must implement this using a function named "
        "`swap_map` with the following arguments: qc, backend.",
        "test": ROUTING_HEADER + ROUTING_TEST + "\ncheck(swap_map)",
    },
    (147, "normal"): {
        "digest": "1b9325ba2ee2ff8031361e07b3f7e4de68fe776e1f25119c59e2db9edd2e4b79",
        "normal_header": MCY_HEADER,
        "prompt": MCY_HEADER + '    """ ' + MCY_REQUIREMENT + '\n    """',
        "test": MCY_TEST,
    },
    (147, "hard"): {
        "digest": "a772dd35663e20eadf098642391966244db139646c1a4b34628f4d89ea9db278",
        "prompt": MCY_REQUIREMENT + "\nYou must implement this using a function named `mcy` "
        "with the following arguments: qc.",
        "test": "from qiskit import QuantumCircuit\n"
        "from qiskit.circuit.library import YGate\n" + MCY_TEST + "\ncheck(mcy)",
    },
    (116, "hard"): {
        "digest": "548733e9c66ce4a782794d7cd3aeff29e38624e563f6eedd102c9479d320f2a6",
        "prompt": "Synthesize an evolution gate using MatrixExponential for a given Pauli "
        "string and time.\n"
        "The Pauli string can be any combination of 'I', 'X', 'Y', and 'Z'.\n"
        "Return the resulting QuantumCircuit.\n"
        "You must implement this using a function named "
        "`synthesize_evolution_gate` with the following arguments: "
        "pauli_string, time.",
        "test": "from qiskit.circuit.library import PauliEvolutionGate\n"
        "from qiskit.synthesis import MatrixExponential\n"
        "from qiskit import QuantumCircuit\n"
        "from qiskit.quantum_info import Pauli, Operator\n"
        "import numpy as np\n"
        "def check(candidate):\n"
        '    pauli_string = "X"\n'
        "    time = 1.0\n"
        "    \n"
        "    qc = candidate(pauli_string, time)\n"
        '    assert isinstance(qc, QuantumCircuit), "The function should return a '
        'QuantumCircuit"\n'
        '    assert qc.size() > 0, "The circuit should not be empty"\n'
        "    \n"
        "    ideal_solution = QuantumCircuit(1)\n"
        "    ideal_solution.rx(2 * time, 0)\n"
        "    \n"
        '    assert np.allclose(Operator(qc), Operator(ideal_solution)), "The '
        'synthesized circuit does not match the expected evolution"\n'
        "\n"
        "check(synthesize_evolution_gate)",
    },
    (116, "normal"): {
        "digest": "e91d1fdee6400859d41d0ec5ba98da055ebd8978f3ef0a63c555b858fc3a151c",
        "prompt": "from qiskit.circuit.library import PauliEvolutionGate\n"
        "from qiskit.synthesis import MatrixExponential\n"
        "from qiskit import QuantumCircuit\n"
        "from qiskit.quantum_info import Pauli, Operator\n"
        "import numpy as np\n"
        "def synthesize_evolution_gate(pauli_string: str, time: float) -> "
        "QuantumCircuit:\n"
        '    """ Synthesize an evolution gate using MatrixExponential for a '
        "given Pauli string and time.\n"
        "    The Pauli string can be any combination of 'I', 'X', 'Y', and "
        "'Z'.\n"
        "    Return the resulting QuantumCircuit.\n"
        '    """',
        "test": "def check(candidate):\n"
        '    pauli_string = "X"\n'
        "    time = 1.0\n"
        "    \n"
        "    qc = candidate(pauli_string, time)\n"
        '    assert isinstance(qc, QuantumCircuit), "The function should return '
        'a QuantumCircuit"\n'
        '    assert qc.size() > 0, "The circuit should not be empty"\n'
        "    \n"
        "    ideal_solution = QuantumCircuit(1)\n"
        "    ideal_solution.rx(2 * time, 0)\n"
        "    \n"
        '    assert np.allclose(Operator(qc), Operator(ideal_solution)), "The '
        'synthesized circuit does not match the expected evolution"\n',
    },
    (120, "hard"): {
        "digest": "664c1c740b6ee44cd7a4c11522c7b39c15e983237304e015adb787d839f53bfb",
        "prompt": "Create a QuantumCircuit with a Diagonal gate applied to the qubits.\n"
        "The diagonal elements are provided in the list 'diag'.\n"
        "You must implement this using a function named "
        "`create_diagonal_circuit` with the following arguments: diag.",
        "test": "from qiskit.circuit.library import Diagonal\n"
        "from qiskit import QuantumCircuit\n"
        "from qiskit.quantum_info import Operator\n"
        "def check(candidate):\n"
        "    diag = [1, 1j, -1, -1j]\n"
        "    qc = candidate(diag)\n"
        '    assert isinstance(qc, QuantumCircuit), "The function should return a '
        'QuantumCircuit"\n'
        "    \n"
        "    op_circuit = Operator(qc)\n"
        "    \n"
        "    expected_diagonal = Diagonal(diag)\n"
        "    op_expected = Operator(expected_diagonal)\n"
        "    \n"
        '    assert op_circuit.equiv(op_expected), "The circuit does not match '
        'the expected Diagonal gate"\n'
        "\n"
        "check(create_diagonal_circuit)",
    },
    (120, "normal"): {
        "digest": "fd4704a010c3b682442a8c0ef5e468d8b5483a98843e65a17043bc075be60d90",
        "prompt": "from qiskit.circuit.library import Diagonal\n"
        "from qiskit import QuantumCircuit\n"
        "from qiskit.quantum_info import Operator\n"
        "def create_diagonal_circuit(diag: list) -> QuantumCircuit:\n"
        '    """ Create a QuantumCircuit with a Diagonal gate applied to the '
        "qubits.\n"
        "    The diagonal elements are provided in the list 'diag'.\n"
        '    """',
        "test": "def check(candidate):\n"
        "    diag = [1, 1j, -1, -1j]\n"
        "    qc = candidate(diag)\n"
        '    assert isinstance(qc, QuantumCircuit), "The function should return '
        'a QuantumCircuit"\n'
        "    \n"
        "    op_circuit = Operator(qc)\n"
        "    \n"
        "    expected_diagonal = Diagonal(diag)\n"
        "    op_expected = Operator(expected_diagonal)\n"
        "    \n"
        '    assert op_circuit.equiv(op_expected), "The circuit does not match '
        'the expected Diagonal gate"\n',
    },
    (125, "hard"): {
        "digest": "8af190241144f88d18bb8520425d0e18f6ba8d909b08a003af3ad58981069a4e",
        "prompt": "Given a QuantumCircuit, convert it into a gate equivalent to the "
        "action of the input circuit and return it.\n"
        "You must implement this using a function named `circ_to_gate` with the "
        "following arguments: circ.",
        "test": "from qiskit.converters import circuit_to_gate\n"
        "def check(candidate):\n"
        "    from qiskit import QuantumCircuit, QuantumRegister\n"
        "    from qiskit.circuit.gate import Gate\n"
        "    from qiskit.quantum_info import Operator\n"
        "    from qiskit.circuit.library import ZGate\n"
        '    q = QuantumRegister(3, "q")\n'
        "    circ = QuantumCircuit(q)\n"
        "    circ.h(q[0])\n"
        "    circ.cx(q[0], q[1])\n"
        "    custom_gate = candidate(circ)\n"
        '    assert type(custom_gate) == Gate, f"Expected Gate, got '
        '{type(custom_gate).__name__}"\n'
        '    assert custom_gate.num_qubits == 3, f"Expected 3 qubits, got '
        '{custom_gate.num_qubits}"\n'
        '    assert custom_gate.num_clbits == 0, f"Expected 0 classical bits, got '
        '{custom_gate.num_clbits}"\n'
        "\n"
        '    q = QuantumRegister(1, "q")\n'
        "    circ = QuantumCircuit(q)\n"
        "    circ.h(q)\n"
        "    circ.x(q)\n"
        "    circ.h(q)\n"
        "    hxh_gate = candidate(circ)\n"
        "    hxh_op = Operator(hxh_gate)\n"
        "    z_op = Operator(ZGate())\n"
        '    assert hxh_op.equiv(z_op), "Quantum states or operators are not '
        'equivalent"\n'
        "\n"
        "check(circ_to_gate)",
    },
    (125, "normal"): {
        "digest": "c841a3d4c550728239b15f4925deda88fb4434943373aa2ced2eea07ac662d9e",
        "prompt": "from qiskit.converters import circuit_to_gate\n"
        "def circ_to_gate(circ):\n"
        '    """ Given a QuantumCircuit, convert it into a gate equivalent to '
        "the action of the input circuit and return it.\n"
        '    """',
        "test": "def check(candidate):\n"
        "    from qiskit import QuantumCircuit, QuantumRegister\n"
        "    from qiskit.circuit.gate import Gate\n"
        "    from qiskit.quantum_info import Operator\n"
        "    from qiskit.circuit.library import ZGate\n"
        '    q = QuantumRegister(3, "q")\n'
        "    circ = QuantumCircuit(q)\n"
        "    circ.h(q[0])\n"
        "    circ.cx(q[0], q[1])\n"
        "    custom_gate = candidate(circ)\n"
        '    assert type(custom_gate) == Gate, f"Expected Gate, got '
        '{type(custom_gate).__name__}"\n'
        '    assert custom_gate.num_qubits == 3, f"Expected 3 qubits, got '
        '{custom_gate.num_qubits}"\n'
        '    assert custom_gate.num_clbits == 0, f"Expected 0 classical bits, '
        'got {custom_gate.num_clbits}"\n'
        "\n"
        '    q = QuantumRegister(1, "q")\n'
        "    circ = QuantumCircuit(q)\n"
        "    circ.h(q)\n"
        "    circ.x(q)\n"
        "    circ.h(q)\n"
        "    hxh_gate = candidate(circ)\n"
        "    hxh_op = Operator(hxh_gate)\n"
        "    z_op = Operator(ZGate())\n"
        '    assert hxh_op.equiv(z_op), "Quantum states or operators are not '
        'equivalent"\n',
    },
    (145, "hard"): {
        "digest": "4686264b9fcfb9f485454ada4ff69bc3b8a9c82ba2f00393aabc9ce3f5386f56",
        "prompt": (
            "Return the inverse qft circuit for n qubits.\n"
            "You must implement this using a function named `qft_inverse` with the "
            "following arguments: n."
        ),
        "test": QFT_IMPORTS + QFT_TEST + "\ncheck(qft_inverse)",
    },
    (145, "normal"): {
        "digest": "b27bf15d386365113ae9183d68753559f1355d9055df6b41dbb8d0defbf3cb6c",
        "normal_header": QFT_IMPORTS + "def qft_inverse(n: int):\n",
        "prompt": (
            QFT_IMPORTS + "def qft_inverse(n: int):\n"
            '    """ Return the inverse qft circuit for n qubits.\n'
            '    """'
        ),
        "test": QFT_TEST,
    },
}
