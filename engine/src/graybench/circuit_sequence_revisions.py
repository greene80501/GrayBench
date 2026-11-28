"""Protected checks for ordered operation slots and complete circuit actions."""

from graybench.fixed_gate_revisions import COMPOSITE_PRIMITIVES
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.rotation_revisions import COMMON_REQUIREMENTS, OUTPUT_BYTES, ROTATION_GRAPH_LIMITS
from graybench.upstream import UpstreamJudge

SEQUENCE_RECIPES = {
    "qhe44-tensor-action-graph-v1": (44, "tensor_circuits", ""),
    "qhe69-controlled-s-sequence-graph-v1": (
        69,
        "create_quantum_circuit_based_h0_cs01_h1_csdg10",
        "",
    ),
    "qhe70-fredkin-sequence-graph-v1": (
        70,
        "create_quantum_circuit_based_h0_cswap012_h1_csdg10",
        "",
    ),
    "qhe71-controlled-root-x-sequence-graph-v1": (
        71,
        "create_quantum_circuit_based_h0_csx01_h1",
        "",
    ),
    "qhe87-delay-sequence-graph-v1": (87, "quantum_circuit_with_delay", ""),
    "qhe130-inverse-action-graph-v1": (130, "inv_circuit", "n"),
}

# Pinned record and digest with the public prompt and checker omitted.
SOURCE_RECORDS = {
    (44, "normal"): (
        "71981f672c2b6c3f8664a9c32d81d043199bf7651e3ad6cc31a5075a8f013b9b",
        "a7b668801351742af0070a979b6fe041e9e393c79586a234ac69d291ffb017d6",
    ),
    (44, "hard"): (
        "d223894d6548612dc0c1f2e0125958a67c2ba8e5bf636a72b653618dd93d6432",
        "99ab22c0a2dc63b4082998a0d802c34e3fa4d390083babf84e83be2d313ccae7",
    ),
    (69, "normal"): (
        "594404fae071412f652400b8956c2343fb4e3550fc3a806b3303e2712b084801",
        "2f87e3abba77ffde769dfaff82226c50529189237c5728ea15c9a7b414ec4859",
    ),
    (69, "hard"): (
        "e1840bc221cf7c1d87e9d4f17c483ddd0ea813094a9cd6b2284c2caf961eb40a",
        "e9f1fb1da10f71980b9475bbc192419ea7e97c66966f5e5cb4a5440bdd5d5595",
    ),
    (70, "normal"): (
        "7a97e9e7300ac175baec660ae9691a947bcd0f538d8e7f5191b746c9185128a5",
        "91a18000f12af930cd24d59abec2e78b2a56a29e4fffb6f2e40b0e7215eaf776",
    ),
    (70, "hard"): (
        "ac59c74739803e315314f215b567ccc434572cde73b8d662492766a3396bd4b1",
        "3cfbcc788ffa42cd7e5999df46cb24df172b5f6335209a3bd0d72628ba5180f5",
    ),
    (71, "normal"): (
        "79b83a78073df48c9917258cde1a9128f8bd5776f7f324693ba30651335552b6",
        "fecaf51fb44d37959779aa679451370c66d4f5400310e9f6c9600376b6d80f92",
    ),
    (71, "hard"): (
        "addd2b6cf1e1dc5c3daf601486624084d58fc56e7aea7e248e2040d4a321cd7d",
        "34dd0e55e27e5d8b7b84c3ea91f56af11ed9d1f3150e0860f596c4be06b1738f",
    ),
    (87, "normal"): (
        "22f3670701c675b3f4fff9cdc8a41443cc38ba0e70b0963f69bd2cf025dcf1c7",
        "fa901687c34769b4757791e8ab65388dfb14483335a321f9cc178ea8daeb32d9",
    ),
    (87, "hard"): (
        "fab77b11a892fb2a0599dd9953c8ca5371f6601a58de92daf3315ca43146d414",
        "cf2a9bde9ea278622bcf8c6415376190f51975c146c59dafde250344a81f1a7a",
    ),
    (130, "normal"): (
        "569ac8ebbc37bf89b02d8c2ebc9ce9a1aa33d14ba64e0e2a3b27cba0798453c3",
        "8c075269e6766cdba384bf362585e0a2060ba8dbed70fb6be11e9ca533f8005f",
    ),
    (130, "hard"): (
        "b1c4ef6f6cfd9566e2ea201fdf7c42f5b4e59e888d968fe89b39ed1ee80e017e",
        "baa581758d80002fdf14ad35b0ccb240c459b28e8348b1b612e1d135cdc52bd1",
    ),
}
REQUIREMENTS = {
    44: (
        "Return a three-qubit circuit implementing CRY(0.2) tensor X. Use little-endian "
        "basis |q2 q1 q0>: X acts on qubit 0 and RY(0.2 radians) on qubit 2 is controlled "
        "by qubit 1 in state one. The entire circuit action is graded."
    ),
    69: (
        "Return a two-qubit circuit with this sequence: H on qubit 0, controlled-S "
        "on qubits 0 and 1, H on qubit 1, and controlled-S dagger on qubits 1 and 0."
    ),
    70: (
        "Return a three-qubit circuit with this sequence: H on qubit 0, Fredkin with "
        "control 0 and swap targets 1 and 2, H on qubit 1, and controlled-S dagger "
        "on qubits 1 and 0."
    ),
    71: (
        "Return a two-qubit circuit with this sequence: H on qubit 0, the closed "
        "controlled square-root of X (Qiskit CSX) with control 0 and target 1, and "
        "H on qubit 1."
    ),
    87: (
        "Return a one-qubit circuit with this sequence: H on qubit 0, a Qiskit "
        "Delay of exactly 100 dt (backend time steps) on qubit 0, and H on qubit 0."
    ),
    130: (
        "For integer n between 5 and 8 inclusive, return an n-qubit circuit implementing "
        "the inverse of H on zero-indexed qubits 1 and 2 followed by closed CX gates "
        "from 1 to 3 and from 2 to 4. All other qubits have identity action. The entire "
        "circuit action is graded."
    ),
}
ACTION_RULE = (
    " Graph-supported numeric unitary gates and equivalent decompositions are allowed. "
    "The full complex operator is compared up to global phase at absolute tolerance 1e-10."
)
SEQUENCE_RULE = (
    " After wrapper expansion, each specified operation occupies one slot in this order "
    "on the specified set of qubits. A graph-supported numeric gate with the same action "
    "on those qubits is accepted up to global phase at absolute tolerance 1e-10."
)


def requirements(number):
    rule = ACTION_RULE if number in (44, 130) else SEQUENCE_RULE
    return REQUIREMENTS[number] + rule + " No unbound parameters." + COMMON_REQUIREMENTS


CHECK = (
    """def check(candidate):
    from importlib.metadata import version

    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.circuit import Barrier, Delay, Gate, Instruction
    from qiskit.circuit.library import CSGate, CSdgGate, CSwapGate, CSXGate, GlobalPhaseGate, HGate
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Operator

    from graybench.graph_control_flow import native_operation

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for protected circuit checks')

    task = SEQUENCE_TASK
    tolerance = 1e-10
    remaining = 256

"""
    + COMPOSITE_PRIMITIVES
    + """
    def unitary(operation, size):
        assert isinstance(operation, Gate), 'Expected a numeric unitary gate'
        try:
            part = Operator(operation)
        except (QiskitError, TypeError, ValueError) as exc:
            raise AssertionError('Expected a numeric unitary gate') from exc
        matrix = part.data
        assert (
            matrix.shape == (size, size)
            and np.all(np.isfinite(matrix))
            and np.allclose(matrix.conj().T @ matrix, np.eye(size), atol=tolerance, rtol=0)
        ), 'Expected a numeric unitary gate'
        return part

    def same_action(actual, expected, message):
        overlap = np.vdot(expected, actual)
        assert abs(overlap) > 0, message
        phase = overlap / abs(overlap)
        assert np.allclose(actual, phase * expected, atol=tolerance, rtol=0), message

    def action(circuit, width):
        nonlocal remaining
        remaining = 256
        actual = Operator(np.eye(1 << width, dtype=complex))
        for operation, wires in primitives(circuit, tuple(range(width))):
            actual = actual.compose(unitary(operation, 1 << len(wires)), qargs=wires)
        return actual.data

    if task == 44:
        cosine, sine = np.cos(0.1), np.sin(0.1)
        rotation = np.array([[cosine, -sine], [sine, cosine]])
        cry = np.kron(np.eye(2), np.diag([1, 0])) + np.kron(rotation, np.diag([0, 1]))
        expected = np.kron(cry, np.array([[0, 1], [1, 0]]))
        same_action(action(candidate(), 3), expected, 'Incorrect full tensor action')
    elif task == 130:
        h = np.array([[1, 1], [1, -1]]) / np.sqrt(2)
        columns = np.arange(16)
        cx_permutation = np.eye(16)[:, columns ^ ((columns & 3) << 2)]
        core = np.kron(np.eye(4), np.kron(h, h)) @ cx_permutation
        for width in range(5, 9):
            expected = np.kron(np.eye(1 << (width - 5)), np.kron(core, np.eye(2)))
            same_action(action(candidate(width), width), expected, 'Incorrect full inverse action')
    else:
        width, slots = {
            69: (2, [(HGate(), (0,)), (CSGate(), (0, 1)), (HGate(), (1,)), (CSdgGate(), (1, 0))]),
            70: (3, [(HGate(), (0,)), (CSwapGate(), (0, 1, 2)),
                     (HGate(), (1,)), (CSdgGate(), (1, 0))]),
            71: (2, [(HGate(), (0,)), (CSXGate(), (0, 1)), (HGate(), (1,))]),
            87: (1, [(HGate(), (0,)), (Delay(100), (0,)), (HGate(), (0,))]),
        }[task]
        operations = list(primitives(candidate(), tuple(range(width))))
        assert len(operations) == len(slots), 'Incorrect operation sequence length'
        for (operation, wires), (reference, expected_wires) in zip(operations, slots, strict=True):
            assert set(wires) == set(expected_wires), 'Incorrect operands in operation sequence'
            if reference.base_class is Delay:
                assert (
                    operation.base_class is Delay and operation.duration == 100
                    and operation.unit == 'dt'
                ), 'Expected a delay of 100 dt'
                continue
            size = 1 << len(wires)
            positions = tuple(expected_wires.index(wire) for wire in wires)
            part = unitary(operation, size)
            positioned = Operator(np.eye(size, dtype=complex)).compose(part, qargs=positions)
            same_action(positioned.data, reference.to_matrix(), 'Incorrect gate action in sequence')
"""
)


def revised_task(task, recipe):
    number, entry, arguments = SEQUENCE_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    contract = requirements(number)
    if suite == "normal":
        annotation = " -> QuantumCircuit" if number == 44 else ""
        prompt = (
            "from qiskit import QuantumCircuit\n"
            f"def {entry}({arguments}){annotation}:\n"
            f'    """{contract}"""\n'
        )
    else:
        prompt = contract + f" Implement {entry}({arguments}) in Python."
    checker = CHECK.replace("SEQUENCE_TASK", str(number))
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
    raise ValueError("Expected the exact pinned task or its exact circuit sequence revision")


class CircuitSequenceJudge:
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
            raise ValueError("Circuit sequence checking requires its frozen delta graph limits")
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
            raise ValueError("Revise the circuit sequence task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        number, _, _ = SEQUENCE_RECIPES[self.recipe]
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
