"""Pinned circuit transformation, approximation, and graph-state recipes."""

from pathlib import Path
from textwrap import indent

from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.seeded_count_revisions import LIMIT, LIMITS
from graybench.upstream import UpstreamJudge

TRANSFORM_RECIPES = {
    "qhe76-hxh-wire-rewrite-graph-v1": (76, "create_hxh_pass", "circuit"),
    "qhe100-clifford-t-approximation-graph-v1": (100, "sol_kit_decomp", "circuit"),
    "qhe101-kyoto-stabilizer-state-graph-v1": (101, "get_graph_state", ""),
}
SOURCE_RECORDS = {
    (76, "normal"): (
        "67f83d0fc869f32817e053f0ca9b5a1c5d0553fad99f2c16049dcd6c89f7da60",
        "0396cbfab03e269315a076e6bc0097b07b7ce893970ff3ab02b6983e1f51aeff",
    ),
    (100, "normal"): (
        "a8608352ff1bee0963043cfdf9f7b3fd4744229107e35d10ee92cde6682a4579",
        "902dfb1517198c0990d601a84c5b8eca2ecd5c6310950b7398a1508f21a512ac",
    ),
    (101, "normal"): (
        "f50439bde916c84a735081a7031a6f1dfacaa2c17a889769441d7f530c72b1f1",
        "c71fcbf805ed1792ed495489bbed20bdcd6763e51814a412d3118f68bd7a654a",
    ),
    (76, "hard"): (
        "6a30401e7b230f0dd3b04de8eece5a4bbf288065c4716c319e900cda9ee3e425",
        "6e0e39446bbd9631605191aa074a44d2d55959b61311730d2fb5c6ca354292f7",
    ),
    (100, "hard"): (
        "c517630d936fd83a42123478a84e905a626359875d2af80499b1903b7724d21a",
        "671742d40711a62ab2130efa81b6ac926c999d34be18870ddf1ef6490da8970c",
    ),
    (101, "hard"): (
        "589e3039daca6e17d8aafc853d9eb4eb8b360852f13b3f3944d48f7f30d74e4a",
        "4091327212117c6bd6b77f10123e4dbb78e8d7f6f8c2061a7ed8527e829a5407",
    ),
}
COMMON = (
    " Use Python 3.12, Qiskit 2.4.2, Qiskit IBM Runtime 0.45.0 and local computation. "
    "Return a plain QuantumCircuit in the declared logical bit order. "
    "Use the registered Qiskit graph interface. The graph message, state and cumulative "
    "output limits are each 16 MiB with depth 128, 100,000 nodes and edges "
    "and 512 KiB each of array and matrix storage."
)
CONTRACTS = {
    76: (
        "Apply a Z-to-H-X-H transformation to the supplied circuit and return the "
        "result. Replace each ordinary one-qubit Z with exactly H, X, H on the same "
        "logical wire. Retain all other gates, their ordered operands, their numeric "
        "parameters, barrier scopes and measurements with their classical destinations. "
        "Preserve order for instructions sharing a quantum or classical bit. "
        "Disjoint instructions may be reordered. Preserve the input global phase "
        "modulo 2*pi within 1e-10. The input has one through five qubits, zero through "
        "three classical bits and at most 16 instructions. Input gate names are "
        "h, x, y, z, s, t, rx, ry, rz, cx, cz, ccz and swap, with numeric parameters. "
        "A barrier or terminal measurement is also allowed. Return at most 48 instructions."
    ),
    100: (
        "Decompose the one-qubit operations of the supplied bound circuit into standard "
        "H, T and Tdg gates with a Solovay-Kitaev approximation. The circuit has one "
        "through three qubits, zero classical bits and at most 12 instructions. "
        "Input gates are H, T, Tdg, RX, RY, RZ, P, U, CX and CZ with finite numeric "
        "parameters. Keep each CX and CZ on its original ordered operands, preserving "
        "the order of the two-qubit gates on each wire. The full operator and each "
        "wire segment between two-qubit gates must agree with the original up to global "
        "phase with spectral-norm error at most 0.10. For each comparison, multiply "
        "the reference matrix by the phase of the complex Frobenius inner product "
        "of the reference and candidate matrices, then compute the operator norm "
        "of the difference. Return at most 4096 instructions and no extra wires. "
        "Choose the approximation configuration to fit that budget."
    ),
    101: (
        "Return the graph state circuit of the installed FakeKyoto coupling map. "
        "Physical device qubit i is circuit qubit i. Deduplicate the directed edges "
        "as undirected, and include all 127 qubits. Starting from the all-zero state, "
        "prepare the state equivalent to applying H to each qubit and CZ once per "
        "distinct undirected edge. Return a circuit without classical bits and at most "
        "1024 standard id, h, x, y, z, s, sdg, sx, sxdg, rx, ry, rz, cx, cy, cz "
        "or swap gates. Each rotation angle theta must satisfy "
        "|exp(i*theta) - exp(i*k*pi/2)| <= 1e-10 for some integer k. "
        "Any equivalent stabilizer "
        "state preparation is accepted up to global phase."
    ),
}
REFERENCES = {
    76: """from qiskit import QuantumCircuit
from qiskit.circuit.library import ZGate
from qiskit.converters import circuit_to_dag
from qiskit.transpiler import PassManager, TransformationPass

class RewriteZ(TransformationPass):
    def run(self, dag):
        replacement = QuantumCircuit(1)
        replacement.h(0)
        replacement.x(0)
        replacement.h(0)
        hxh = circuit_to_dag(replacement)
        for node in dag.op_nodes():
            if node.op.base_class is ZGate:
                dag.substitute_node_with_dag(node, hxh)
        return dag

return PassManager(RewriteZ()).run(circuit)
""",
    100: """from qiskit.transpiler import PassManager
from qiskit.transpiler.passes import Optimize1qGatesDecomposition, SolovayKitaev

return PassManager([
    Optimize1qGatesDecomposition(basis=['u', 'cx', 'cz']),
    SolovayKitaev(recursion_degree=2, depth=20),
]).run(circuit)
""",
    101: """from qiskit import QuantumCircuit
from qiskit_ibm_runtime.fake_provider import FakeKyoto

device = FakeKyoto()
edges = {tuple(sorted(pair)) for pair in device.coupling_map.get_edges()}
qc = QuantumCircuit(device.num_qubits)
qc.h(range(device.num_qubits))
for a, b in sorted(edges):
    qc.cz(a, b)
return qc
""",
}


def revised_task(task, recipe):
    number, entry, arguments = TRANSFORM_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    prefix = f"def {entry}({arguments}):\n"
    requirement = CONTRACTS[number] + COMMON
    reference = indent(REFERENCES[number], "    ")
    if suite == "normal":
        prompt = prefix + f'    """{requirement}"""\n'
    else:
        prompt = requirement + f" Implement {entry}({arguments}) in Python."
        reference = prefix + reference
    source = Path(__file__).with_name("transform_oracle.py").read_text(encoding="utf-8")
    checker = source + f"\n\nTRANSFORM_TASK = {number}\n"
    if task.digest == pinned:
        return task.model_copy(
            update={
                "public": task.public.model_copy(update={"prompt": prompt}),
                "canonical_solution": reference,
                "upstream_test": checker,
            }
        )
    context = task.model_dump(mode="json")
    del context["public"]["prompt"], context["canonical_solution"], context["upstream_test"]
    if (
        task.public.prompt == prompt
        and task.canonical_solution == reference
        and task.upstream_test == checker
        and identity(context) == context_digest
    ):
        return task
    raise ValueError("Expected the exact pinned Circuit transformation task or its exact revision")


class TransformJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        self.number, _, _ = TRANSFORM_RECIPES[recipe]
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", LIMITS) != LIMITS
            or kwargs.pop("graph_state_limit", None) not in (None, LIMIT)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", LIMIT) != LIMIT
        ):
            raise ValueError("Circuit transformation requires its frozen graph limits")
        self.inner = UpstreamJudge(
            protocol=4,
            graph_transport="delta-v1",
            graph_limits=LIMITS,
            output_limit=LIMIT,
            **kwargs,
        )

    def revise(self, task):
        return revised_task(task, self.recipe)

    def configuration(self, task):
        if self.revise(task) != task:
            raise ValueError("Revise Circuit transformation before generation and judgment")
        payload, inner = self.inner.configuration(task)
        return payload, {
            "track": self.recipe,
            "source": source_manifest(),
            "source_task_digest": SOURCE_RECORDS[self.number, task.public.suite][0],
            "task_digest": task.digest,
            "public_contract_digest": task.public.digest,
            "public_contract": CONTRACTS[self.number] + COMMON,
            "inner": inner,
            "release_eligible": False,
        }

    def evaluate(self, task, completion):
        _, manifest = self.configuration(task)
        result = self.inner.evaluate(task, completion)
        return Judgment(
            result.outcome, identity(manifest), {"manifest": manifest, "inner": result.evidence}
        )
