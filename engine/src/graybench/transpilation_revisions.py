"""Pinned compilation, layout, scheduling and routing evaluation recipes."""

from pathlib import Path
from textwrap import indent

from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.seeded_count_revisions import LIMIT, LIMITS
from graybench.upstream import UpstreamJudge

TRANSPILATION_RECIPES = {
    "qhe16-cairo-physical-compilation-graph-v1": (
        16,
        "transpile_circuit",
        "circuit",
    ),
    "qhe18-sydney-ghz-readout-graph-v1": (
        18,
        "transpile_circuit_noopt",
        "",
    ),
    "qhe19-toronto-ghz-compilation-graph-v1": (
        19,
        "transpile_circuit_maxopt",
        "",
    ),
    "qhe21-oslo-dense-bell-graph-v1": (
        21,
        "transpile_circuit_dense",
        "",
    ),
    "qhe22-auckland-alap-schedule-graph-v1": (
        22,
        "transpile_circuit_alap",
        "circuit=None",
    ),
    "qhe25-lookahead-logical-routing-graph-v1": (
        25,
        "passmanager_Lookahead",
        "coupling",
    ),
}
SOURCE_RECORDS = {
    (16, "normal"): (
        "c1d5bbc528fec8d87a4e445289fc7bc53063ae59a34b23aa9efd0fbec12c0d10",
        "a096171dc717b31a70e8ff596f442674f055d674b2ff98dff296a6a017838deb",
    ),
    (18, "normal"): (
        "37cce286601234b9ca842bf14e73eacb23b792f11a9df9964663f84ddcd6e7b2",
        "4818e61f8e5d88e2f17b3540a947ff970df1e4c98fc134ad5ee568c999074041",
    ),
    (19, "normal"): (
        "b7a80bc8e3209643abd2c1ed147f67f015d418713313c6856a74aa6d01b24ff5",
        "0d7fb2ab4869d9f7374f8750a4f82de0008d94d7a4065769cca06e3865d016ea",
    ),
    (21, "normal"): (
        "077c042565383deb5f68036e4ca92ea42dadffac2a0f3fb64b53954a63a965bd",
        "8f764b990003162be241ac2fbb06e968d55d861d1a9d20104056f5b615a5fa21",
    ),
    (22, "normal"): (
        "2b25b066e0f3535d6d5a45df9989fc1646056a4fd342e091b5d86c6ff4479c14",
        "99e544a9271730c019391f6f892228d3aec97bb2baa3390a9fdd843218cfaea7",
    ),
    (25, "normal"): (
        "c43b01d19ffc740e6c2fa8b28b96eb08d82188dcb8e12d7e0bdba97bbcbb889a",
        "8e9024a7e62c26d86490652f0381ae2756bdadacc7a3ca6a5ab9ab36739b2caa",
    ),
    (16, "hard"): (
        "77aaaa8940ab84558e1cea61e518123739a01386ce895319531339c3ccd6c6f3",
        "451e1e652f00324c546b6d5f6bd6d8884bd5d5372b4bcdc7820b4e2f0c8624a1",
    ),
    (18, "hard"): (
        "24e570278c3ca4e90bea6812ff08cf5a225232c312feadf062e1589d8fb326a2",
        "0c73c3adf679ceab4fd08a77b0d946edd053de4487a330b706b080d54cdfccc2",
    ),
    (19, "hard"): (
        "113346937d0ecb8acb1717e4a63f06830eec6baecad16704fd018b34a697d29b",
        "1d13f1f99be0bf7c50cb6b74290042992c36700fec40d20f05f813b876aac63b",
    ),
    (21, "hard"): (
        "6cc44147840bc57e371a70c695f209a4a44fbb9cb05ef6d9618486c0583055c7",
        "001a798b5c687408697ebbc61b5993f871b2392453809860125a85169c1ca121",
    ),
    (22, "hard"): (
        "d121a7782fa13b2c79e35a5560410eacbeaf54588e55a90125509209f879fcab",
        "1bd0444b00a9984a5e4e595fb9a2a52905206c3d45dfba4504f309c17aff8f34",
    ),
    (25, "hard"): (
        "cd33899b9f18c35bf534a4c6fcba35e579597440dc5a9649372ed8426a98a658",
        "bfd8156c9226653b41912625294d015607390d6a94ca88b47a2a1b64f4383bca",
    ),
}
GHZ = (
    " Make the logical GHZ circuit with H on logical qubit 0 followed by CX from "
    "logical qubit 0 to each other logical qubit."
)
BELL = " The Bell circuit has H on logical qubit 0 followed by CX from qubit 0 to qubit 1."
COMPILED = (
    " Return a physical QuantumCircuit covering the full backend with a standard "
    "TranspileLayout containing the original input count and both layout permutations. "
    "Retain the logical operation up to global phase and preserve the classical bit count. "
    "Use only standard gates supported by the target on their exact operands. "
    "Keep measurements terminal on their qubits and directed to the original classical "
    "indices. Preserve coherent layout maps, circuit bit order and operation values."
)
CLIFFORD = " Any parameterized native gate must use angles in multiples of pi/2."
COMMON = (
    " Use Python 3.12, Qiskit 2.4.2, Qiskit IBM Runtime 0.45.0 and local computation. "
    "Return at most 512 instructions. Use the registered Qiskit graph interface. "
    "The graph message, state and cumulative output limits are each 16 MiB with depth "
    "128, 100,000 nodes and edges and 512 KiB each of array and matrix storage."
)
CONTRACTS = {
    16: (
        "Compile circuit for FakeCairoV2 with the optimization level 1 preset. "
        "The input is a QuantumCircuit of two through five qubits with up to three "
        "classical bits, at most 12 operations, and numeric standard H, X, RX, RY, RZ, "
        "CX, CZ, CP or SWAP gates. It may be empty or end with measurements of distinct "
        "qubits into distinct classical bits. At most nine physical wires may be active "
        "in the output, counting wires of unitary gates, the initial logical placement "
        "and any wires moved by routing. Compare the full mapped operator up to global "
        "phase at absolute tolerance 1e-9 and zero relative tolerance." + COMPILED
    ),
    18: (
        "Compile a ten-qubit GHZ circuit for FakeSydneyV2 with the level 0 preset."
        + GHZ
        + " Add a full logical barrier and measure each logical qubit into its own "
        "same-index classical bit. Preserve initial mapping logical i to physical i. "
        "The barrier covers the ten final logical positions before measurement."
        + COMPILED
        + CLIFFORD
    ),
    19: (
        "Compile an eleven-qubit GHZ circuit for FakeTorontoV2 with the level 3 preset."
        + GHZ
        + " End the logical circuit with a single barrier across its eleven final "
        "logical positions. Use a nontrivial initial logical layout and gate depth "
        "below 150. Do not add measurements." + COMPILED + CLIFFORD
    ),
    21: (
        "Compile a two-qubit Bell circuit for FakeOslo with the level 1 preset and "
        "dense layout. The initial logical pair must share a physical connection."
        + BELL
        + COMPILED
        + CLIFFORD
    ),
    22: (
        "Compile a two-qubit Bell circuit for FakeAuckland with the level 1 preset and "
        "as-late-as-possible scheduling when circuit is omitted."
        + BELL
        + " Otherwise compile the supplied bound two- through four-qubit QuantumCircuit, "
        "which contains one through 12 standard H, X, "
        "S, SX, CX, CZ or SWAP gates without classical bits. Return the standard Qiskit "
        "schedule with integer dt duration and instruction start times. For the emitted "
        "gate order, use the shortest feasible total duration, then start each gate at "
        "its latest feasible time. Pad each wire with operations to the schedule "
        "duration using positive integer dt delays. Idle wires may omit padding. "
        "An empty optimized circuit uses zero dt and has no scheduled starts." + COMPILED + CLIFFORD
    ),
    25: (
        "Route a seven-qubit GHZ circuit using LookaheadSwap with coupling supplied as "
        "a list of ordered two-integer physical edges on qubits 0 through 6. Treat the "
        "links as undirected for this routing-only pass. The graph is connected."
        + GHZ
        + " Start from identity placement. Return a seven-qubit QuantumCircuit without "
        "classical bits and at most 128 standard H, CX and SWAP gates. Every CX and SWAP "
        "must use a link. The judge traces emitted SWAPs to infer the final logical "
        "layout and checks the entire logical operator up to global phase. Restoring "
        "the final layout to identity is optional."
    ),
}
PRESET = """from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime.fake_provider import {backend}

return generate_preset_pass_manager(
    optimization_level={level}, backend={backend}(), seed_transpiler=21{options},
).run(circuit)
"""
REF_GHZ = """circuit = QuantumCircuit({width})
circuit.h(0)
circuit.cx(0, range(1, {width}))
"""
REFERENCES = {
    16: PRESET.format(backend="FakeCairoV2", level=1, options=""),
    18: (
        "from qiskit import QuantumCircuit\n"
        + REF_GHZ.format(width=10)
        + "circuit.measure_all()\n"
        + PRESET.format(backend="FakeSydneyV2", level=0, options="")
    ),
    19: (
        "from qiskit import QuantumCircuit\n"
        + REF_GHZ.format(width=11)
        + "circuit.barrier()\n"
        + PRESET.format(backend="FakeTorontoV2", level=3, options="")
    ),
    21: (
        "from qiskit import QuantumCircuit\n"
        + REF_GHZ.format(width=2)
        + PRESET.format(backend="FakeOslo", level=1, options=", layout_method='dense'")
    ),
    22: (
        "from qiskit import QuantumCircuit\n"
        + "if circuit is None:\n"
        + indent(REF_GHZ.format(width=2), "    ")
        + PRESET.format(backend="FakeAuckland", level=1, options=", scheduling_method='alap'")
    ),
    25: (
        """from qiskit import QuantumCircuit
from qiskit.transpiler import CouplingMap, PassManager
from qiskit.transpiler.passes import LookaheadSwap
"""
        + REF_GHZ.format(width=7)
        + "return PassManager(LookaheadSwap(CouplingMap(coupling))).run(circuit)\n"
    ),
}


def revised_task(task, recipe):
    number, entry, arguments = TRANSPILATION_RECIPES[recipe]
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
    source = Path(__file__).with_name("transpilation_oracle.py").read_text(encoding="utf-8")
    checker = source + f"\n\nTRANSPILATION_TASK = {number}\n"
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
    raise ValueError("Expected the exact pinned Transpilation task or its exact revision")


class TranspilationJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        self.number, _, _ = TRANSPILATION_RECIPES[recipe]
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", LIMITS) != LIMITS
            or kwargs.pop("graph_state_limit", None) not in (None, LIMIT)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", LIMIT) != LIMIT
        ):
            raise ValueError("Transpilation requires its frozen graph limits")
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
            raise ValueError("Revise Transpilation before generation and judgment")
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
