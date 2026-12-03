"""Pinned circuit DAG and OpenQASM export evaluation recipes."""

from pathlib import Path
from textwrap import indent

from graybench.identity import identity
from graybench.judge import Judgment
from graybench.provenance import source_manifest
from graybench.seeded_count_revisions import LIMIT, LIMITS
from graybench.upstream import UpstreamJudge

REPRESENTATION_RECIPES = {
    "qhe26-bell-wire-dag-graph-v1": (26, "bell_dag", ""),
    "qhe27-hadamard-append-dag-graph-v1": (27, "apply_op_back", ""),
    "qhe85-qasm2-export-graph-v1": (85, "convert_quantum_circuit_to_qasm_string", "circuit"),
    "qhe94-qasm3-export-graph-v1": (94, "convert_quantum_circuit_to_qasm_string", "circuit"),
}
SOURCE_RECORDS = {
    (26, "normal"): (
        "741f042d9840cf5200ea6266de54152255af8f180e19253598346e802d5da11a",
        "e6a0e5ba24d821ade82005c3e80376db8e7b99245fbf245b412a639b8a2b6d17",
    ),
    (27, "normal"): (
        "52e6941bb88769d8a058037b7b528e6c1f2ec769d42fd37d81225c6703a3be2c",
        "ad9958bfa5511edf97a5a830c067abd2a36b47860648c62b0f194249245796b8",
    ),
    (85, "normal"): (
        "9f4f7d22c5bbe8ab54d114ad734656f0e902bb1835f020d5f7dc1cc3ccae2042",
        "5b45471d6aca327bf1cc7f1b970e4a0a32ca8f18047b44cfe27966d84ed4c897",
    ),
    (94, "normal"): (
        "466ec174271d1e7425bdc760cbe873b640f46d20a34c16d0baf76a2320576d5d",
        "1ce32ea490e08c3be9c8d92e22c5cb87b05a2870e7ffc3d10f87fbdf5f20f8f6",
    ),
    (26, "hard"): (
        "990560cd6799e04f60a18b800fbd301f0da725455efcd6cc7fbf46f10e0e1785",
        "b33c117c2e95124a62b64db39275bdbbc601d6969abf178042ab7c9103a86bd5",
    ),
    (27, "hard"): (
        "cf6aadbb205ddf3a030c87f57013a9ef2ae0376e03fd77a99a3f2c99c4dfa955",
        "094129afed13346c4104e461a4bec31730c7f35c87506fadec633c2bba30ab9a",
    ),
    (85, "hard"): (
        "7cd844b2237bc14a67c3a917c52a8b70c44ea44a1b0a07569471696981dd3496",
        "54d31b5f5d31fc31195c1906357bfa55c2259d2b89c6228d79b3db765763346c",
    ),
    (94, "hard"): (
        "e6ca562c1077569bc6381b890e985c07b276835cb96ce47ffe6bcc8c1a784c64",
        "391c9d862ea403935199ca023a3e2045fb0ef326170619aec90120fd87f0dd21",
    ),
}
DAG_CONTRACT = (
    " Return a Qiskit DAGCircuit using register-backed wires. The judge receives an immutable "
    "projection of ordered wires, register memberships, and bounded operation data, including "
    "standard numeric gates, finite unitary matrices on at most four wires, barriers and "
    "measurements. DAG node identifiers and incidental metadata are ignored. A projection "
    "can carry at most 16 wires of each kind and 128 operations."
)
QASM_CONTRACT = (
    " The input has one to four qubits and zero to four classical bits in distinct, "
    "non-overlapping named registers. Preserve register names, bit order, and the relative "
    "positions and operands of measurements, resets and barriers. Between these events, "
    "preserve the full unitary action up to overall phase. Valid mathematically equivalent "
    "gate decompositions and formatting are accepted. Preserve the input circuit's "
    "register layout and operational meaning. The output has at most 8192 ASCII characters, "
    "128 statements, and delimiter nesting at most 24. It uses literal register sizes. "
    "Custom unitary gate definitions are allowed and are expanded to depth eight. "
    "At most 256 instructions are visited after expansion."
)
COMMON = (
    " The runtime is Qiskit 2.4.2. The judge uses absolute tolerance 1e-10 with zero "
    "relative tolerance for numeric comparisons. The graph message, state and cumulative "
    "output limits are each 16 MiB. Graph depth is 128, with at most 100,000 nodes and "
    "edges and 512 KiB each of array and matrix storage."
)
CONTRACTS = {
    26: (
        "Return a three-qubit DAG preparing the phi-plus Bell state on qubits 0 and 1 "
        "from |000>, up to one overall phase. Leave qubit 2 untouched except for "
        "optional barriers. Zero to three classical bits are allowed. An optional "
        "single terminal readout measures qubit 0 into classical bit 0." + DAG_CONTRACT
    ),
    27: (
        "Return a three-qubit DAG with a Hadamard on qubit 0, a closed-control CX from "
        "qubit 0 to qubit 1, and the appended Hadamard on qubit 0, in that order. "
        "Allow optional barriers and zero to three unused classical bits." + DAG_CONTRACT
    ),
    85: (
        "Given circuit, return a Python str encoding it in OpenQASM 2.0. Use only the "
        "optional standard qelib1.inc include. With that include, Qiskit's swap "
        "extension is allowed when swap is undeclared. The input contains bound numeric "
        "unitary gates, measurements, resets and barriers, with no classical branches."
        + QASM_CONTRACT
    ),
    94: (
        "Given circuit, return a Python str encoding it in OpenQASM 3. The optional "
        "include is stdgates.inc. Use bound numeric unitary gates, measurement, reset, "
        "barrier, and if/else on classical bits or register equality. Preserve branch "
        "boundaries and semantics for all assignments. Alongside bounded unitary definitions, the "
        "registered parser accepts up to four nested blocks and no loops or external "
        "definitions. Gate modifiers can use inv, ctrl and negctrl with at most three "
        "modifiers per gate and a literal control count of one through four if given. "
        "Ranges, operand sets, concatenation, shifts, power expressions and annotations are "
        "excluded. Gate operands including controls must fit four wires. Integer literals "
        "are bounded by 1000000 in magnitude. The parsed tree is limited to 4096 nodes "
        "and all gate definition expansions together to 4096 operations. Use OpenQASM "
        "parser and Qiskit OpenQASM importer version 0.5.0." + QASM_CONTRACT
    ),
}
REFERENCES = {
    26: """from qiskit.converters import circuit_to_dag
qc = QuantumCircuit(3, 1)
qc.h(0)
qc.cx(0, 1)
qc.measure(0, 0)
return circuit_to_dag(qc)
""",
    27: """from qiskit.circuit.library import HGate
from qiskit.converters import circuit_to_dag
qc = QuantumCircuit(3)
qc.h(0)
qc.cx(0, 1)
dag = circuit_to_dag(qc)
dag.apply_operation_back(HGate(), [dag.qubits[0]])
return dag
""",
    85: """from qiskit import qasm2
return qasm2.dumps(circuit)
""",
    94: """from qiskit import qasm3
return qasm3.dumps(circuit)
""",
}


def revised_task(task, recipe):
    number, entry, arguments = REPRESENTATION_RECIPES[recipe]
    suite = task.public.suite
    pinned, context_digest = SOURCE_RECORDS[number, suite]
    prefix = f"from qiskit import QuantumCircuit\ndef {entry}({arguments}):\n"
    requirement = CONTRACTS[number] + COMMON
    reference = indent(REFERENCES[number], "    ")
    if suite == "normal":
        prompt = prefix + f'    """{requirement}"""\n'
    else:
        prompt = requirement + f" Implement {entry}({arguments}) in Python."
        reference = prefix + reference
    source = (
        Path(__file__).with_name("circuit_representation_oracle.py").read_text(encoding="utf-8")
    )
    checker = source + f"\n\nREPRESENTATION_TASK = {number}\n"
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
    raise ValueError("Expected the exact pinned circuit representation task or its exact revision")


class CircuitRepresentationJudge:
    def __init__(self, recipe, **kwargs):
        self.recipe = recipe
        self.number, _, _ = REPRESENTATION_RECIPES[recipe]
        if (
            kwargs.pop("protocol", 4) != 4
            or kwargs.pop("graph_transport", "delta-v1") != "delta-v1"
            or kwargs.pop("graph_batch", "none") != "none"
            or kwargs.pop("graph_limits", LIMITS) != LIMITS
            or kwargs.pop("graph_state_limit", None) not in (None, LIMIT)
            or kwargs.pop("trusted_observation_policy", None) is not None
            or kwargs.pop("output_limit", LIMIT) != LIMIT
        ):
            raise ValueError("Circuit representations require their frozen graph limits")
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
            raise ValueError("Revise the circuit representation before generation and judgment")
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
