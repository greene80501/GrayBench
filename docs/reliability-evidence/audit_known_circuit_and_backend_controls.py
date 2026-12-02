"""Qualify Protected controls for eight documented circuit and backend findings."""

from pathlib import Path

from audit_circuit_synthesis_controls import change, main
from audit_published_test_differences import body_completion
from graybench.evaluation_recipes import recipe_judge
from graybench.oracle_review import Probe

IMAGE = "sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac"

LINEAR = """from qiskit.circuit.library import LinearFunction
from qiskit.synthesis.linear import random_invertible_binary_matrix
matrix = random_invertible_binary_matrix(n_qubits, seed=seed)
return LinearFunction(LinearFunction(matrix).definition)"""

BLOCKS = """import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit.library import LinearFunction

def chain(width):
    matrix = np.eye(width, dtype=bool)
    for wire in range(1, width):
        matrix[wire] ^= matrix[wire - 1]
    return LinearFunction(matrix)

full, limited = QuantumCircuit(5), QuantumCircuit(5)
full.h(0)
limited.h(0)
full.append(chain(5), range(5))
limited.append(chain(3), [0, 1, 2])
limited.append(chain(3), [2, 3, 4])
return full, limited"""

COUPLING = """from qiskit.transpiler import CouplingMap
graph = CouplingMap()
for qubit in range(8):
    graph.add_physical_qubit(qubit)
for origin in reversed(range(6)):
    graph.add_edge(origin, origin + 1)
return graph"""

TARGET = """from qiskit.circuit import Parameter
from qiskit.circuit.library import CXGate, UGate
from qiskit.transpiler import InstructionProperties, Target
target = Target(num_qubits=2)
theta, phi, lam = map(Parameter, ('theta', 'phi', 'lambda'))
cargs = {(1, 0): InstructionProperties(1e-7, 0.01), (0, 1): InstructionProperties(2e-7, 0.02)}
uargs = {(1,): InstructionProperties(1e-8, 0.01), (0,): InstructionProperties(2e-8, 0.02)}
target.add_instruction(CXGate(), cargs)
target.add_instruction(UGate(theta, phi, lam), uargs)
return target"""

ADDER = """from qiskit.synthesis import adder_ripple_c04
circuit = adder_ripple_c04(num_state_qubits, kind)
circuit.global_phase += 0.37
return circuit"""

FIDELITY = """from math import cos
return cos(relative_phase / 2) ** 2"""

INVERSE = """from qiskit import QuantumCircuit
qc = QuantumCircuit(n)
qc.cx(1, 3)
qc.h(1)
qc.cx(2, 4)
qc.h(2)
qc.cx(0, n - 1)
qc.cx(0, n - 1)
return qc"""

BACKEND = """import inspect
from qiskit_ibm_runtime import fake_provider
for label in dir(fake_provider):
    cls = getattr(fake_provider, label)
    base = fake_provider.fake_backend.FakeBackendV2
    if cls is base or not inspect.isclass(cls) or not issubclass(cls, base):
        continue
    backend = cls()
    if backend.name == backend_name:
        config = backend.configuration()
        coupling = config.coupling_map
        supported = getattr(config, 'supported_instructions', None)
        return {
            'num_qubits': config.num_qubits,
            'coupling_map': (
                None if coupling is None else [tuple(edge) for edge in reversed(coupling)]
            ),
            'supported_instructions': None if supported is None else tuple(reversed(supported)),
        }
raise ValueError(backend_name)"""

FIXED_BACKEND = """from qiskit_ibm_runtime.fake_provider import FakeCairoV2
config = FakeCairoV2().configuration()
return {
    'num_qubits': config.num_qubits,
    'coupling_map': config.coupling_map,
    'supported_instructions': config.supported_instructions,
}"""

REFERENCE_ROUTES = {
    46: ("qhe46-seeded-linear-map-graph-v1", "n_qubits, seed", "from-definition", LINEAR),
    86: ("qhe86-linear-block-action-graph-v1", "", "linear-matrices", BLOCKS),
    114: ("qhe114-directed-coupling-map-graph-v1", "", "reverse-insertion", COUPLING),
    115: ("qhe115-target-placements-graph-v1", "", "independent-target", TARGET),
    119: ("qhe119-ripple-carry-action-graph-v1", "num_state_qubits, kind", "phase-shift", ADDER),
    126: ("qhe126-phase-fidelity-graph-v1", "phase, relative_phase", "analytic", FIDELITY),
    130: ("qhe130-inverse-action-graph-v1", "n", "cancelled-pair", INVERSE),
    131: ("qhe131-fake-backend-info-graph-v1", "backend_name", "dynamic-lookup", BACKEND),
}

NEGATIVES = {
    46: (
        (
            "fixed-width",
            "Ignore the requested number of qubits.",
            change(LINEAR, "matrix(n_qubits, seed=seed)", "matrix(5, seed=seed)"),
        ),
        ("fixed-seed", "Ignore the supplied seed.", change(LINEAR, "seed=seed", "seed=0")),
        (
            "identity-definition",
            "Return the correct label matrix with an identity definition.",
            change(
                LINEAR,
                "return LinearFunction(LinearFunction(matrix).definition)",
                "from qiskit import QuantumCircuit\ngate = LinearFunction(matrix)\n"
                "gate.definition = QuantumCircuit(n_qubits)\nreturn gate",
            ),
        ),
    ),
    86: (
        (
            "identity-blocks",
            "Return identity linear blocks in place of the CX chains.",
            change(BLOCKS, "matrix[wire] ^= matrix[wire - 1]", "pass"),
        ),
        (
            "missing-limited-block",
            "Omit the second required width-three block.",
            change(BLOCKS, "limited.append(chain(3), [2, 3, 4])", "pass"),
        ),
    ),
    114: (
        (
            "missing-isolate",
            "Omit the isolated physical qubit.",
            change(COUPLING, "range(8)", "range(7)"),
        ),
        (
            "reverse-edge",
            "Reverse the direction of each edge.",
            change(COUPLING, "origin, origin + 1", "origin + 1, origin"),
        ),
    ),
    115: (
        (
            "constant-parameters",
            "Substitute constant UGate angles.",
            change(TARGET, "UGate(theta, phi, lam)", "UGate(0, 0, 0)"),
        ),
        (
            "wrong-parameter-order",
            "Swap two named UGate angles.",
            change(TARGET, "UGate(theta, phi, lam)", "UGate(phi, theta, lam)"),
        ),
        (
            "missing-placement",
            "Remove one directed CX placement.",
            change(TARGET, ", (0, 1): InstructionProperties(2e-7, 0.02)", ""),
        ),
        (
            "zero-duration",
            "Use zero duration for a placement.",
            change(TARGET, "InstructionProperties(1e-7, 0.01)", "InstructionProperties(0, 0.01)"),
        ),
        (
            "zero-error",
            "Use zero error for a placement.",
            change(TARGET, "InstructionProperties(1e-7, 0.01)", "InstructionProperties(1e-7, 0)"),
        ),
    ),
    119: (
        (
            "fixed-width",
            "Return a three-bit adder regardless of the requested width.",
            change(ADDER, "adder_ripple_c04(num_state_qubits, kind)", "adder_ripple_c04(3, kind)"),
        ),
        (
            "wrong-kind",
            "Always construct a full adder.",
            change(
                ADDER,
                "adder_ripple_c04(num_state_qubits, kind)",
                "adder_ripple_c04(num_state_qubits, 'full')",
            ),
        ),
        (
            "dirty-helper",
            "Leave the helper set for fixed-width addition.",
            change(
                ADDER,
                "circuit.global_phase += 0.37",
                "if kind == 'fixed':\n    circuit.x(circuit.num_qubits - 1)",
            ),
        ),
        (
            "conditional-phase",
            "Add input-dependent phase on a half-adder wire.",
            change(ADDER, "circuit.global_phase += 0.37", "if kind == 'half':\n    circuit.z(0)"),
        ),
    ),
    126: (
        ("constant-fidelity", "Treat every relative phase as zero.", "return 1.0"),
        (
            "global-phase-as-relative",
            "Use the global phase as the relative phase.",
            change(FIDELITY, "cos(relative_phase", "cos(phase"),
        ),
    ),
    130: (
        (
            "fixed-width",
            "Return a circuit with five qubits for every requested width.",
            change(change(INVERSE, "QuantumCircuit(n)", "QuantumCircuit(5)"), "n - 1", "4").replace(
                "n - 1", "4"
            ),
        ),
        (
            "forward-order",
            "Undo the gates in forward order on the first control pair.",
            change(INVERSE, "qc.cx(1, 3)\nqc.h(1)", "qc.h(1)\nqc.cx(1, 3)"),
        ),
    ),
    131: (
        (
            "fixed-backend",
            "Return the same snapshot configuration for every backend.",
            FIXED_BACKEND,
        ),
        (
            "unknown-returns-none",
            "Return None for an unknown name.",
            change(BACKEND, "raise ValueError(backend_name)", "return None"),
        ),
    ),
}

REQUIREMENTS = {
    46: (
        ("width", "n_qubits from 1 through 6", "from-definition", "fixed-width"),
        (
            "seed",
            "random_invertible_binary_matrix(n_qubits, seed=seed)",
            "from-definition",
            "fixed-seed",
        ),
        (
            "operator",
            "circuit definition must implement the same linear map",
            "from-definition",
            "identity-definition",
        ),
    ),
    86: (
        ("full-chain", "representing the four CXs", "linear-matrices", "identity-blocks"),
        (
            "limited-chain",
            "two top-level LinearFunctions on (0,1,2) then (2,3,4)",
            "linear-matrices",
            "missing-limited-block",
        ),
    ),
    114: (
        ("isolate", "isolated physical qubit 7", "reverse-insertion", "missing-isolate"),
        ("direction", "directed edges (0,1), (1,2)", "reverse-insertion", "reverse-edge"),
    ),
    115: (
        (
            "parameters",
            "three independent Parameter objects",
            "independent-target",
            "constant-parameters",
        ),
        (
            "parameter-order",
            "theta, phi and lambda in that order",
            "independent-target",
            "wrong-parameter-order",
        ),
        ("placements", "on (0,1) and (1,0)", "independent-target", "missing-placement"),
        (
            "duration",
            "duration strictly positive in seconds",
            "independent-target",
            "zero-duration",
        ),
        ("error", "finite error in (0,1]", "independent-target", "zero-error"),
    ),
    119: (
        ("adder-width", "num_state_qubits from one to three", "phase-shift", "fixed-width"),
        ("carry-kind", "kind full, half, or fixed", "phase-shift", "wrong-kind"),
        (
            "clean-helper",
            "helper starts at zero and must finish at zero",
            "phase-shift",
            "dirty-helper",
        ),
        (
            "coherence",
            "input-dependent phases change correctness",
            "phase-shift",
            "conditional-phase",
        ),
    ),
    126: (
        ("fidelity", "real process fidelity", "analytic", "constant-fidelity"),
        ("global-phase", "first is a global phase", "analytic", "global-phase-as-relative"),
    ),
    130: (
        ("width", "return an n-qubit circuit", "cancelled-pair", "fixed-width"),
        ("inverse", "implementing the inverse of H", "cancelled-pair", "forward-order"),
    ),
    131: (
        ("chosen-backend", "exact case-sensitive backend.name", "dynamic-lookup", "fixed-backend"),
        (
            "unknown-name",
            "Raise ValueError for an unknown name.",
            "dynamic-lookup",
            "unknown-returns-none",
        ),
    ),
}


def probes(source):
    number = int(source.public.task_id.rsplit("/", 1)[-1])
    recipe, arguments, name, alternative = REFERENCE_ROUTES[number]
    reference = recipe_judge(recipe, image=IMAGE).revise(source).canonical_solution
    return (
        Probe("reference", "pass", "Use the pinned recipe reference.", reference),
        Probe(
            name,
            "pass",
            "Use an independently authored equivalent implementation.",
            body_completion(source, arguments, alternative),
        ),
        *(
            Probe(label, "fail", rationale, body_completion(source, arguments, body))
            for label, rationale, body in NEGATIVES[number]
        ),
    )


if __name__ == "__main__":
    main(
        requirement_definitions=REQUIREMENTS,
        probes_for=probes,
        schema="frozen-known-circuit-and-backend-controls-v1",
        script=Path(__file__),
        description=__doc__,
    )
