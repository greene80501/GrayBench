import json
from pathlib import Path
from textwrap import indent

import pytest
from graph_control_support import run_graph_control
from test_bloch_coverage_revisions import IMAGE
from test_bloch_coverage_revisions import pinned as pinned

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.evaluation_recipes import recipe_judge
from graybench.extraction import extract
from graybench.identity import canonical
from graybench.mixed_task_conditions import RecipeCondition, task_key
from graybench.providers import adapter

RECIPES = {
    16: "qhe16-cairo-physical-compilation-graph-v1",
    18: "qhe18-sydney-ghz-readout-graph-v1",
    19: "qhe19-toronto-ghz-compilation-graph-v1",
    21: "qhe21-oslo-dense-bell-graph-v1",
    22: "qhe22-auckland-alap-schedule-graph-v1",
    25: "qhe25-lookahead-logical-routing-graph-v1",
}
ARGS = {16: "circuit", 18: "", 19: "", 21: "", 22: "circuit=None", 25: "coupling"}
POLICY = "unique_entrypoint_fence_v4"
IMPORTS = """from qiskit import QuantumCircuit, transpile
from qiskit.transpiler import CouplingMap, PassManager
from qiskit.transpiler.passes import LookaheadSwap
from qiskit_ibm_runtime.fake_provider import (
    FakeCairoV2, FakeSydneyV2, FakeTorontoV2, FakeOslo, FakeAuckland,
)
"""
ALTERNATE = {
    16: "return transpile(circuit, FakeCairoV2(), optimization_level=1, seed_transpiler=27)",
    18: """qc = QuantumCircuit(10)
qc.h(0)
for i in range(1, 10):
    qc.cx(0, i)
qc.measure_all()
return transpile(qc, FakeSydneyV2(), optimization_level=0, seed_transpiler=27)
""",
    19: """qc = QuantumCircuit(11)
qc.h(0)
for i in range(1, 11):
    qc.cx(0, i)
qc.barrier()
return transpile(qc, FakeTorontoV2(), optimization_level=3, seed_transpiler=27)
""",
    21: """qc = QuantumCircuit(2)
qc.h(0)
qc.cx(0, 1)
return transpile(qc, FakeOslo(), optimization_level=1, layout_method='dense', seed_transpiler=27)
""",
    22: """if circuit is None:
    circuit = QuantumCircuit(2)
    circuit.h(0)
    circuit.cx(0, 1)
return transpile(circuit, FakeAuckland(), optimization_level=1,
                 scheduling_method='alap', seed_transpiler=27)
""",
    25: """qc = QuantumCircuit(7)
qc.h(0)
for i in reversed(range(1, 7)):
    qc.cx(0, i)
return PassManager(LookaheadSwap(CouplingMap(coupling))).run(qc)
""",
}
WRONG = [
    (
        16,
        "circuit = circuit.copy()\ncircuit.x(0)\n" + ALTERNATE[16],
        "logical circuit action",
    ),
    (
        16,
        "circuit = QuantumCircuit(circuit.num_qubits, circuit.num_clbits)\n" + ALTERNATE[16],
        "logical circuit action",
    ),
    (
        18,
        ALTERNATE[18].replace("qc.measure_all()", "qc.measure_all()\nqc.swap(0, 1)"),
        "terminal measurement",
    ),
    (
        18,
        ALTERNATE[18].replace(
            "qc.measure_all()",
            "qc.measure_all()\na, b = qc.data[-2:]\n"
            "qc.data[-2] = a.replace(clbits=b.clbits)\nqc.data[-1] = b.replace(clbits=a.clbits)",
        ),
        "measurement destinations",
    ),
    (
        18,
        ALTERNATE[18].replace("qc.measure_all()", "qc.measure_all()\nqc.data.pop(0)"),
        "logical circuit action",
    ),
    (
        18,
        ALTERNATE[18].replace("return transpile", "out = transpile")
        + "mapping = out.layout.initial_layout.get_physical_bits()\n"
        "mapping[0], mapping[1] = mapping[1], mapping[0]\nreturn out",
        "inverse permutations",
    ),
    (19, ALTERNATE[19].replace("qc.h(0)", "qc.x(0)"), "logical circuit action"),
    (19, ALTERNATE[19].replace("qc.barrier()", "qc.barrier(list(range(10)))"), "terminal barrier"),
    (21, ALTERNATE[21].replace("qc.cx(0, 1)", "qc.cx(1, 0)"), "logical circuit action"),
    (
        21,
        ALTERNATE[21].replace("return transpile", "out = transpile") + "out.cx(0, 6)\nreturn out",
        "target instruction",
    ),
    (
        21,
        ALTERNATE[21].replace("return transpile", "out = transpile")
        + "out.qubits.reverse()\nreturn out",
        "public bit order",
    ),
    (
        21,
        ALTERNATE[21].replace("return transpile", "out = transpile")
        + "out.rz(0.17, 6)\nout.rz(-0.17, 6)\nreturn out",
        "Clifford rotation",
    ),
    (22, ALTERNATE[22].replace("scheduling_method='alap', ", ""), "schedule"),
    (22, ALTERNATE[22].replace("scheduling_method='alap'", "scheduling_method='asap'"), "ALAP"),
    (
        22,
        ALTERNATE[22].replace("return transpile", "out = transpile")
        + "out._duration += 16\nreturn out",
        "schedule duration",
    ),
    (
        22,
        ALTERNATE[22].replace("return transpile", "out = transpile")
        + """from qiskit.circuit import Delay
index = next(i for i, item in enumerate(out.data) if item.operation.name == 'delay')
old = out.data[index]
op = Delay(old.operation.duration, 'ns')
out.data[index] = old.replace(operation=op)
op._unit = 'dt'
return out
""",
        "Native instruction and Python wrapper disagree",
    ),
    (25, ALTERNATE[25].replace("qc.h(0)", "qc.h(0)\nqc.z(6)"), "routing instruction"),
    (
        25,
        """qc = QuantumCircuit(7)
qc.h(0)
for a, b in coupling:
    qc.cx(a, b)
return qc
""",
        "logical circuit action",
    ),
    (
        25,
        ALTERNATE[25].replace("CouplingMap(coupling)", "CouplingMap.from_full(7)"),
        "coupling edge",
    ),
]
CALLS = {16: 6, 18: 1, 19: 1, 21: 1, 22: 5, 25: 5}


@pytest.fixture(scope="module", autouse=True)
def transpilation_runtime():
    pytest.importorskip("qiskit_ibm_runtime")


def candidate_source(entry, number, body):
    return IMPORTS + f"def {entry}({ARGS[number]}):\n" + indent(body.rstrip() + "\n", "    ")


def compile_candidate(source, entry):
    scope = {}
    exec(compile(source, "<authored-transpiler>", "exec"), scope)
    return scope[entry]


def test_transpilation_routes_freeze_originals_and_request_bodies(pinned, model):
    cache, records = pinned
    sources = tuple(records[number] for number in RECIPES)
    examples = Path(__file__).resolve().parents[1] / "examples"
    rows = json.loads((examples / "qhe-protected-development-conditions.json").read_bytes())
    setup = build_setup(
        "Transpilation conditions",
        model,
        sources,
        IMAGE,
        extraction=POLICY,
        task_conditions={
            task_key(row): RecipeCondition.model_validate(rows[task_key(row)]) for row in sources
        },
    )
    frozen = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for number, source, route in zip(RECIPES, sources, frozen.tasks(cache), strict=True):
        payload, manifest = frozen.judge().configuration(route)
        assert route.source == source
        assert route.public.prompt_format == source.public.prompt_format
        assert route.condition.recipe == RECIPES[number]
        assert not manifest["release_eligible"]
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in route.public.prompt
        judge = recipe_judge(RECIPES[number], image=IMAGE)
        assert judge.revise(route.revised) == route.revised
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"upstream_test": "changed"}))
        request = adapter(model.adapter).prepare(model, route.public, frozen.protocol.system_prompt)
        assert request.digest == frozen.protocol.request_digests[task_key(route)]
        raw = canonical(request.body)
        assert canonical(route.revised.upstream_test)[1:-1] not in raw
        assert canonical(route.revised.canonical_solution)[1:-1] not in raw


@pytest.mark.parametrize("number", RECIPES)
def test_transpilation_references_and_alternatives(pinned, number):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    parts = extract(task.canonical_solution, task.public, POLICY)
    assert not parts.error
    correct = parts.public_prefix + parts.code, candidate_source(entry, number, ALTERNATE[number])
    for answer in correct:
        calls = run_graph_control(task, judge, compile_candidate(answer, entry))
        assert len(calls) == CALLS[number]


@pytest.mark.parametrize(("number", "body", "reason"), WRONG)
def test_transpilation_rejects_wrong_results(pinned, number, body, reason):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    answer = compile_candidate(candidate_source(entry, number, body), entry)
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(task, judge, answer)
