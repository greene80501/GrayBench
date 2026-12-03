"""Protected checks of a fixed two-qubit action and its submitted gate basis."""

from graybench.graph_limits import GraphLimits
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.upstream import UpstreamJudge

FIXED_GATE_RECIPES = {
    "qhe4-matrix-unitary-graph-v1": (4, "create_unitary_from_matrix"),
    "qhe57-swap-cx-graph-v1": (57, "create_swap_gate"),
    "qhe58-ch-cx-ry-graph-v1": (58, "create_ch_gate"),
    "qhe59-cz-cx-h-graph-v1": (59, "create_cz_gate"),
    "qhe60-cy-one-cx-graph-v1": (60, "create_cy_gate"),
}
OUTPUT_BYTES = 1024 * 1024

# Exact pinned digest and digest with only the public prompt and checker omitted.
SOURCE_RECORDS = {
    (4, "normal"): (
        "2f89b0e2b8892c6a74423b2c71593105ce4711961b8204a5254633a869c0510f",
        "603edfcae723f3648bf0bf56c8a1c7869060286a40a855f199e6ee70a6f68fe3",
    ),
    (4, "hard"): (
        "e622fdbeb81b28bfdcf3cf15b6d8396d3b9ad1c07871163a74818144eb67efc4",
        "ef70063a77ed92c28b9e0d1e24316cb9b1b622defb6a6804cfcb0c3e66be9437",
    ),
    (57, "normal"): (
        "80dd5a9b2eacc49306db0e3ecb1d1fe3631e5bf21bebe4c448ee3f8f8315a38d",
        "8dc63615d6bdb3abed189952417ebfc53f54ef9857afd871181af76fa199e23a",
    ),
    (57, "hard"): (
        "70e3d14107acfe0a6a968a698c5b6fba708bbd85fa9f373a37f12f886c1d9b2a",
        "c3ec3c84f43bbcc00464d9bbe6d9b773370cb9d4e76c02e482ecc2e9501359b7",
    ),
    (58, "normal"): (
        "6b7060bcf68bea4ac46a08c4e81343bea2b8715ef14213709f1f54f7fe2637f5",
        "b840b221f2e8757ef5be8ad81dad56e93d4b45cb58115d491e0d66875f5e2960",
    ),
    (58, "hard"): (
        "ec0b8108a2804b7254e12ac03a8dfd1e15030d432a1cb010e5a5da2d39188302",
        "295c1d4ec1d2e467299c727ac9fa150be53d863e5f19defaeb1c83363d504a8a",
    ),
    (59, "normal"): (
        "32c60c4e60c2b24870e902d6db8388f68e8db12f37bce5fc7bf367b541e202e3",
        "bfff263ac2d16a737b9cbb93be2eab44d93a09b66911970160a6426c97f371a4",
    ),
    (59, "hard"): (
        "5aac7245e436e60b651f5e39caebbe8a76123babf55767a797c5c165647e89a0",
        "eb148b9d0d520207f52c13b5c55fc8be26fb227b7d38d5c662f3dd87bdc9a846",
    ),
    (60, "normal"): (
        "b1b0fbcb427948298634748b45c2e2c31a1063204f8faad5850e7de932229773",
        "8ea0620ce259c8489b2b4abed7f03e4001685b88d0da7c521e00a9b3a4af3d70",
    ),
    (60, "hard"): (
        "b3024e28af7044704aa023429572ea18d27c2cdf2707a1cf69857f42ced5de14",
        "e9ff3143a81ad536f522df5e911adba937416d6bca607a98fe59179a670012c0",
    ),
}
REQUIREMENTS = {
    4: (
        "Create a circuit implementing the matrix [[0,0,0,1],[0,0,1,0],[1,0,0,0],[0,1,0,0]]. "
        "Use exactly one two-qubit Qiskit UnitaryGate as the only unitary gate."
    ),
    57: "Implement SWAP between qubits 0 and 1 using only standard CX gates.",
    58: "Implement controlled-H with qubit 0 controlling qubit 1 using only standard CX and RY.",
    59: "Implement controlled-Z between qubits 0 and 1 using only standard CX and H gates.",
    60: (
        "Implement controlled-Y with qubit 0 controlling qubit 1 using exactly one standard CX "
        "and numeric one-qubit unitary gates. The bridge supports standard one-qubit gates, "
        "PauliGate, and UnitaryGate with any finite unitary 2-by-2 matrix."
    ),
}
COMMON_REQUIREMENTS = (
    " Return a Qiskit 2.4.2 QuantumCircuit with exactly two qubits and no classical storage "
    "or unbound parameters. Use computational basis order |q1 q0> with columns as inputs. "
    "A CX activates when its control is one. Barriers and overall numeric global phase are "
    "allowed. Plain Qiskit Gate or Instruction wrappers with explicit circuit definitions "
    "are expanded recursively, preserving wire order. All basis rules and gate counts "
    "apply to the expanded operations. At most eight wrapper levels and 256 instructions "
    "including wrappers and barriers are allowed. The full complex operator is compared "
    "up to one overall phase at absolute tolerance 1e-10. The graph message, state and "
    "cumulative process output limits are 1 MiB."
)

COMPOSITE_PRIMITIVES = """    def primitives(source, wires, depth=0):
        nonlocal remaining
        assert type(source) is QuantumCircuit, 'Expected a QuantumCircuit'
        data = source._data
        intrinsic = data.copy_empty_like()
        assert intrinsic.num_qubits == len(wires), 'Incorrect qubit count'
        assert intrinsic.num_clbits == 0, 'Unexpected classical storage'
        assert not QuantumCircuit._from_circuit_data(data).num_parameters, 'Unbound parameters'
        assert depth <= 8, 'Too many composite definition levels'
        remaining -= len(data)
        assert remaining >= 0, 'Too many instructions including composite definitions'
        wire_map = dict(zip(intrinsic.qubits, wires, strict=True))
        for item in data:
            operation = native_operation(item, intrinsic)
            positions = tuple(wire_map[bit] for bit in item.qubits)
            if operation.base_class in {Barrier, GlobalPhaseGate}:
                continue
            if type(operation) in {Gate, Instruction}:
                definition = operation.definition
                assert definition is not None, 'Missing explicit definition for gate basis check'
                yield from primitives(definition, positions, depth + 1)
            else:
                yield operation, positions
"""

CHECK = (
    """def check(candidate):
    from importlib.metadata import version

    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.circuit import Barrier, Gate, Instruction
    from qiskit.circuit.library import CXGate, GlobalPhaseGate, HGate, RYGate, UnitaryGate
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Operator

    from graybench.graph_control_flow import native_operation

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for fixed gate checking')
    task = FIXED_GATE_TASK
    tolerance = 1e-10
    circuit = candidate()
    remaining = 256

"""
    + COMPOSITE_PRIMITIVES
    + """
    actual = Operator(np.eye(4, dtype=complex))
    gates, cx = 0, 0
    for operation, wires in primitives(circuit, (0, 1)):
        base = operation.base_class
        one_qubit = isinstance(operation, Gate) and len(wires) == 1
        if task == 4:
            allowed = base is UnitaryGate and len(wires) == 2
        elif base is CXGate:
            allowed = operation.ctrl_state == 1
            cx += 1
        else:
            allowed = (
                (task == 58 and base is RYGate)
                or (task == 59 and base is HGate)
                or (task == 60 and one_qubit)
            )
        assert allowed, 'Instruction violates the declared gate basis'
        gates += 1
        try:
            part = Operator(operation)
        except (QiskitError, TypeError, ValueError) as exc:
            raise AssertionError('Instruction does not define a unitary matrix') from exc
        matrix = part.data
        size = 1 << len(wires)
        assert (
            matrix.shape == (size, size)
            and np.all(np.isfinite(matrix))
            and np.allclose(matrix.conj().T @ matrix, np.eye(size), atol=tolerance, rtol=0)
        ), 'Invalid unitary matrix for a submitted gate'
        actual = actual.compose(part, qargs=wires)

    if task == 4:
        assert gates == 1, 'Expected exactly one two-qubit UnitaryGate'
        expected = np.eye(4, dtype=complex)[:, [2, 3, 1, 0]]
    elif task == 57:
        expected = np.eye(4, dtype=complex)[:, [0, 2, 1, 3]]
    else:
        if task == 60:
            assert cx == 1, 'Expected exactly one expanded CX'
        target = {
            58: np.array([[1, 1], [1, -1]]) / np.sqrt(2),
            59: np.diag([1, -1]),
            60: np.array([[0, -1j], [1j, 0]]),
        }[task]
        expected = np.kron(np.eye(2), np.diag([1, 0])) + np.kron(target, np.diag([0, 1]))
    overlap = np.vdot(expected, actual.data)
    assert abs(overlap) > 0, 'Incorrect complete two-qubit action'
    phase = overlap / abs(overlap)
    assert np.allclose(actual.data, phase * expected, atol=tolerance, rtol=0), (
        'Incorrect complete two-qubit action'
    )
"""
)


def revised_task(task, recipe):
    number, entry = FIXED_GATE_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    requirement = REQUIREMENTS[number] + COMMON_REQUIREMENTS
    if suite == "normal":
        imports = "from qiskit import QuantumCircuit\n"
        if number == 58:
            imports += "from numpy import pi\n"
        prompt = imports + f"def {entry}() -> QuantumCircuit:\n" + f'    """{requirement}"""\n'
    else:
        prompt = requirement + f" Implement {entry}() in Python."
    checker = CHECK.replace("FIXED_GATE_TASK", str(number))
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
    raise ValueError("Expected the exact pinned task or its exact fixed gate revision")


class FixedGateJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("trusted_observation_policy", None) is not None
        ):
            raise ValueError("Fixed gate checking requires individual delta graph calls")
        limits = GraphLimits(message_bytes=OUTPUT_BYTES, depth=128)
        if (
            kwargs.pop("output_limit", OUTPUT_BYTES) != OUTPUT_BYTES
            or kwargs.pop("graph_limits", limits) != limits
            or kwargs.pop("graph_state_limit", None) not in (None, OUTPUT_BYTES)
        ):
            raise ValueError("Fixed gate checking requires its frozen graph limits")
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
            raise ValueError("Revise the fixed gate task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        number, _ = FIXED_GATE_RECIPES[self.recipe]
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": REQUIREMENTS[number] + COMMON_REQUIREMENTS,
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
