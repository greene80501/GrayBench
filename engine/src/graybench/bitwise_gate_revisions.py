"""Protected truth-table checks for numeric bitwise circuits."""

from graybench.fixed_gate_revisions import COMPOSITE_PRIMITIVES
from graybench.graph_limits import GraphLimits
from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.upstream import UpstreamJudge

BITWISE_RECIPES = {
    "qhe53-reversible-xor-graph-v1": (53, "xor_gate", 8),
    "qhe54-reversible-and-graph-v1": (54, "and_gate", 3),
    "qhe55-reversible-or-graph-v1": (55, "or_gate", 3),
    "qhe56-reversible-not-graph-v1": (56, "not_gate", 8),
}
OUTPUT_BYTES = 1024 * 1024

# Exact pinned digest and digest with only the public prompt and private test omitted.
SOURCE_RECORDS = {
    (53, "normal"): (
        "efb3503a41f8dd617f5d36998f1a859d1ecc0167be971c0d85bebaebe635430e",
        "4303cb237b34f9a7acdd746e6d70996ec78e56cd688f0befcd3e6ce02b40b750",
    ),
    (53, "hard"): (
        "c543d276b9ce35205b21ece9267980c8755d6ab6042fef33b4e7f7f2c27db8ea",
        "65194e7c353166d45969732e56d9e6fb192ae8f5b60aa8a3714f0a95494e6ce8",
    ),
    (54, "normal"): (
        "83287f7a53fbc9216aaf77732d2672ee0d1311290a25d67ddc827c97eeda8eb0",
        "38ee8b7c203895a6d334a7c069bf775cf6e39a6bdd165e8624187353e8ce2326",
    ),
    (54, "hard"): (
        "f52bf592d38dadd6c64bc6d871d3e68585fbbbdf57985575e826d47ac6643e33",
        "c48d2da0fec35d5bb5e8b6a65dd13a1a4ac56e33d83b037095cc659562e54aa2",
    ),
    (55, "normal"): (
        "78a6a7970bb0b8509ee464b1eb5c919c9d0b91aa9316ae2cc6525b978091c694",
        "7236f4cc555c0cdf25149ad0b614386f899528db465f03ba57676a9f2f629609",
    ),
    (55, "hard"): (
        "b0547f5650ee3c09f2a59704ae07f8cf00a70faca1221411f1cd91b040dcafbc",
        "0968ba46c2ba997df5d86cc7dd500beed5dfe8a5ed2923ac54709e81437837e9",
    ),
    (56, "normal"): (
        "d84980341ea90cebdd2861d377fdd1ad0c49ab466870f386fe0e1077fe032a39",
        "2f8659627ecc45489bbe11a4798c30d976819de7356db3a831f6fc1bf9cffa87",
    ),
    (56, "hard"): (
        "59bfdd71ef348304c40502d579cbdf6ad82decc0a226fa33b8f04d8c301c3839",
        "1a1a9222717a0de880702924cfb9c95e7cf228ec2c6706e3492de06fcb1be3b0",
    ),
}

BINARY_OPERATIONS = {53: "XOR", 54: "AND", 55: "OR"}
COMMON_REQUIREMENTS = (
    " Use Qiskit 2.4.2. Return the circuit with no classical storage, measurements, "
    "resets or free parameters. The judge supplies the initial computational-basis state. "
    "Supported primitive gates have a finite unitary matrix, with at most the wires "
    "at one bit position. Numeric UnitaryGate matrices are allowed. Plain Gate or "
    "Instruction wrappers with explicit circuits are expanded before checking this rule. "
    "Barriers and numeric global phase are allowed. Each basis output may have its own phase. "
    "The judge checks all basis columns in each bit position at absolute magnitude tolerance "
    "1e-10. Use at most eight wrapper levels and 256 instructions including wrappers and "
    "barriers. The graph message, state and cumulative process output limits are 1 MiB."
)


def requirements(number, width):
    if number == 56:
        operation = (
            "Return a QuantumCircuit on exactly eight qubits that complements all eight bits "
            "of the input in place. Each expanded gate acts on one qubit."
        )
    else:
        name = BINARY_OPERATIONS[number]
        operation = (
            f"Return a QuantumCircuit on exactly {3 * width} qubits. Use its three consecutive "
            f"groups of {width} qubits for input a, input b and target t, respectively. Qubit "
            f"positions i, {width}+i and {2 * width}+i are the three wires for bit i, with i=0 "
            f"least significant. For every basis input (a, b, t), preserve a and b and update "
            f"t to t XOR (a {name} b). Each expanded gate acts only on wires for one bit i."
        )
    return operation + COMMON_REQUIREMENTS


CHECK = (
    """def check(candidate):
    import operator
    from importlib.metadata import version

    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.circuit import Barrier, Gate, Instruction
    from qiskit.circuit.library import GlobalPhaseGate
    from qiskit.exceptions import QiskitError
    from qiskit.quantum_info import Operator

    from graybench.graph_control_flow import native_operation

    if version('qiskit') != '2.4.2':
        raise RuntimeError('Expected Qiskit 2.4.2 for bitwise gate checking')
    task, width = BITWISE_CONTRACT
    groups = 1 if task == 56 else 3
    tolerance = 1e-10
    remaining = 256

"""
    + COMPOSITE_PRIMITIVES
    + """
    size = 1 << groups
    blocks = [Operator(np.eye(size, dtype=complex)) for _ in range(width)]
    for operation, wires in primitives(candidate(), tuple(range(width * groups))):
        assert isinstance(operation, Gate) and 1 <= len(wires) <= groups, (
            'Expected numeric unitary gates within the bit width'
        )
        assert len(set(wires)) == len(wires), 'Expected distinct gate operands'
        bit = wires[0] % width
        assert all(wire % width == bit for wire in wires), 'Gate must stay at the same bit position'
        positions = tuple(wire // width for wire in wires)
        try:
            part = Operator(operation)
        except (QiskitError, TypeError, ValueError) as exc:
            raise AssertionError('Gate does not define a unitary matrix') from exc
        matrix = part.data
        gate_size = 1 << len(positions)
        assert (
            matrix.shape == (gate_size, gate_size)
            and np.all(np.isfinite(matrix))
            and np.allclose(matrix.conj().T @ matrix, np.eye(gate_size), atol=tolerance, rtol=0)
        ), 'Invalid unitary matrix for a submitted gate'
        blocks[bit] = blocks[bit].compose(part, qargs=positions)

    expected = np.zeros((size, size))
    if task == 56:
        expected[1, 0] = expected[0, 1] = 1
    else:
        operation = {53: operator.xor, 54: operator.and_, 55: operator.or_}[task]
        for column in range(size):
            a, b = column & 1, (column >> 1) & 1
            row = column ^ (operation(a, b) << 2)
            expected[row, column] = 1

    # Every overall basis input is a product of these verified lane inputs.
    for bit, block in enumerate(blocks):
        assert np.allclose(np.abs(block.data), expected, atol=tolerance, rtol=0), (
            f'Incorrect reversible truth table at bit position {bit}'
        )
"""
)


def revised_task(task, recipe):
    number, entry, width = BITWISE_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    requirement = requirements(number, width)
    prompt = (
        "from qiskit import QuantumCircuit\n"
        f"def {entry}() -> QuantumCircuit:\n"
        f'    """{requirement}"""\n'
        if suite == "normal"
        else requirement + f" Implement {entry}() in Python."
    )
    checker = CHECK.replace("BITWISE_CONTRACT", repr((number, width)))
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
    raise ValueError("Expected the exact pinned task or its exact bitwise revision")


class BitwiseGateJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("trusted_observation_policy", None) is not None
        ):
            raise ValueError("Bitwise gate checking requires individual delta graph calls")
        limits = GraphLimits(message_bytes=OUTPUT_BYTES, depth=128)
        if (
            kwargs.pop("output_limit", OUTPUT_BYTES) != OUTPUT_BYTES
            or kwargs.pop("graph_limits", limits) != limits
            or kwargs.pop("graph_state_limit", None) not in (None, OUTPUT_BYTES)
        ):
            raise ValueError("Bitwise gate checking requires its frozen graph limits")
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
            raise ValueError("Revise the bitwise task before generation and judgment")
        payload, inner = self.inner.configuration(task)
        number, _, width = BITWISE_RECIPES[self.recipe]
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": requirements(number, width),
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
