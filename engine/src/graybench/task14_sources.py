"""Exact pinned Task 14 source text for normal and hard ancestry checks."""

SOURCE_RECORDS = {
    "normal": {
        "digest": "1814bdd0ae1fb2d7796c2c65b23191fb89ee0c0c21b4239bf196ee5164909ce2",
        "prompt": "from qiskit import QuantumCircuit\n"
        "from qiskit_aer import AerSimulator\n"
        "from qiskit_ibm_runtime import Sampler\n"
        "from qiskit.transpiler.preset_passmanagers import "
        "generate_preset_pass_manager\n"
        "def bell_each_shot() -> list[str]:\n"
        '    """ Run a phi plus Bell circuit using Qiskit Sampler with the Aer '
        "simulator as backend for 100 shots and return measurement results for "
        "each shots. To do so, transpile the circuit using a pass manager with "
        "optimization level as 1.\n"
        '    """',
        "test": "def check(candidate):\n"
        "    result = candidate()\n"
        '    assert isinstance(result, list), f"Expected list instance, got '
        '{type(result).__name__}"\n'
        '    assert len(result) > 0, f"Expected length > 0, got {len(result)}"\n'
        '    assert set(result) == {"00", "11"}, "Sets do not match"\n',
        "canonical_solution": "\n"
        "    bell = QuantumCircuit(2)\n"
        "    # Apply gates\n"
        "    bell.h(0)\n"
        "    bell.cx(0, 1)\n"
        "    bell.measure_all()\n"
        "\n"
        "    # choose simulator backend\n"
        "    backend = AerSimulator()\n"
        "    # Transpile for simulator\n"
        "    pass_manager = "
        "generate_preset_pass_manager(optimization_level=1, "
        "backend=backend)\n"
        "    bell_circ = pass_manager.run(bell)\n"
        "    sampler = Sampler(mode=backend)\n"
        "    result = sampler.run([bell_circ],shots=100).result()\n"
        "    memory = result[0].data.meas.get_bitstrings()\n"
        "    return memory\n",
    },
    "hard": {
        "digest": "f64f0c6638fd2b1014c75017c9ace0f06808d0b001df265d95f3ae939a9767c5",
        "prompt": "Run a phi plus Bell circuit using Qiskit Sampler with the Aer simulator "
        "as backend for 100 shots and return measurement results for each shots. "
        "To do so, transpile the circuit using a pass manager with optimization "
        "level as 1.\n"
        "You must implement this using a function named `bell_each_shot` with no "
        "arguments.",
        "test": "from qiskit import QuantumCircuit\n"
        "from qiskit_aer import AerSimulator\n"
        "from qiskit_ibm_runtime import Sampler\n"
        "from qiskit.transpiler.preset_passmanagers import "
        "generate_preset_pass_manager\n"
        "def check(candidate):\n"
        "    result = candidate()\n"
        '    assert isinstance(result, list), f"Expected list instance, got '
        '{type(result).__name__}"\n'
        '    assert len(result) > 0, f"Expected length > 0, got {len(result)}"\n'
        '    assert set(result) == {"00", "11"}, "Sets do not match"\n'
        "\n"
        "check(bell_each_shot)",
        "canonical_solution": "from qiskit import QuantumCircuit\n"
        "from qiskit_aer import AerSimulator\n"
        "from qiskit_ibm_runtime import Sampler\n"
        "from qiskit.transpiler.preset_passmanagers import "
        "generate_preset_pass_manager\n"
        "\n"
        "def bell_each_shot():\n"
        "    bell = QuantumCircuit(2)\n"
        "    # Apply gates\n"
        "    bell.h(0)\n"
        "    bell.cx(0, 1)\n"
        "    bell.measure_all()\n"
        "\n"
        "    # choose simulator backend\n"
        "    backend = AerSimulator()\n"
        "    # Transpile for simulator\n"
        "    pass_manager = "
        "generate_preset_pass_manager(optimization_level=1, "
        "backend=backend)\n"
        "    bell_circ = pass_manager.run(bell)\n"
        "    sampler = Sampler(mode=backend)\n"
        "    result = sampler.run([bell_circ],shots=100).result()\n"
        "    memory = result[0].data.meas.get_bitstrings()\n"
        "    return memory\n",
    },
}
