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
    102: "qhe102-verified-backend-instruction-ranking-graph-v1",
    104: "qhe104-verified-backend-qft-cost-graph-v1",
}
POLICY = "unique_entrypoint_fence_v4"
IMPORTS = """from qiskit import QuantumCircuit, transpile
from qiskit.synthesis.qft import synth_qft_full
from qiskit_ibm_runtime.fake_provider import (
    FakeAuckland, FakeBrisbane, FakeKyiv, FakeKyoto, FakeOsaka, FakeSherbrooke,
)
"""
ALTERNATE = {
    102: """if circuit is None:
    circuit = QuantumCircuit(2)
    circuit.h(0)
    circuit.cx(0, 1)
compiled = {}
for backend in (FakeAuckland(), FakeKyoto(), FakeKyiv()):
    compiled[backend.name] = transpile(
        circuit, backend, optimization_level=0, seed_transpiler=1234,
    )
winner = min(sorted(compiled, reverse=True), key=lambda name: compiled[name].size())
return winner, compiled
""",
    104: """import numpy as np
if circuit is None:
    circuit = synth_qft_full(4)
compiled = {}
for backend in (FakeBrisbane(), FakeSherbrooke(), FakeOsaka()):
    compiled[backend.name] = transpile(
        circuit, backend, optimization_level=3, seed_transpiler=1234,
    )
recorded = []
for output in compiled.values():
    gates = [(len(item.qubits), item.operation.name) for item in output.data]
    cost = sum(5 if arity == 2 else 1 if name == 'rz' else 2 for arity, name in gates)
    recorded.append(np.int64(cost))
return max(recorded), compiled
""",
}
WRONG = [
    (102, "return 'fake_auckland'", "pair", 1),
    (
        102,
        ALTERNATE[102].replace("return winner, compiled", "return 'fake_kyiv', compiled"),
        "minimum instruction count",
        1,
    ),
    (
        102,
        ALTERNATE[102].replace(
            "return winner, compiled", "compiled.pop('fake_kyoto')\nreturn winner, compiled"
        ),
        "exact three backends",
        1,
    ),
    (
        102,
        ALTERNATE[102].replace(
            "return winner, compiled", "compiled['fake_kyiv'].rz(0, 0)\nreturn winner, compiled"
        ),
        "preset metric",
        1,
    ),
    (104, "return 190", "pair", 1),
    (
        104,
        ALTERNATE[104].replace("return max(recorded), compiled", "return True, compiled"),
        "maximum weighted cost",
        1,
    ),
    (
        104,
        ALTERNATE[104].replace(
            "return max(recorded), compiled",
            "compiled['fake_osaka'].rz(.31, 0)\nreturn max(recorded), compiled",
        ),
        "logical circuit action",
        1,
    ),
    (
        104,
        ALTERNATE[104].replace(
            "return max(recorded), compiled", "return max(recorded) - 1, compiled"
        ),
        "maximum weighted cost",
        1,
    ),
]
CALLS = {102: 5, 104: 5}


@pytest.fixture(scope="module", autouse=True)
def runtime():
    pytest.importorskip("qiskit_ibm_runtime")


def candidate_source(entry, number, body):
    return IMPORTS + f"def {entry}(circuit=None):\n" + indent(body.rstrip() + "\n", "    ")


def compile_candidate(source, entry):
    scope = {}
    exec(compile(source, "<authored-backend-ranking>", "exec"), scope)
    return scope[entry]


def test_ranking_routes_preserve_pins_and_freeze_provider_prompts(pinned, model):
    cache, records = pinned
    sources = tuple(records[number] for number in RECIPES)
    examples = Path(__file__).resolve().parents[1] / "examples"
    rows = json.loads((examples / "qhe-protected-development-conditions.json").read_bytes())
    setup = build_setup(
        "Backend ranking conditions",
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
def test_ranked_reference_and_alternate_candidates(pinned, number):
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


@pytest.mark.parametrize(("number", "body", "reason", "calls"), WRONG)
def test_ranked_backend_mutants(pinned, number, body, reason, calls):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    answer = compile_candidate(candidate_source(entry, number, body), entry)
    seen = []

    def observed(*args):
        seen.append(args)
        return answer(*args)

    with pytest.raises(AssertionError, match=reason):
        run_graph_control(task, judge, observed)
    assert len(seen) == calls


def test_qft_cost_rejects_reusing_the_default_on_another_input(pinned):
    _, records = pinned
    judge = recipe_judge(RECIPES[104], image=IMAGE)
    task = judge.revise(records[104])
    entry = task.public.entry_point
    correct = compile_candidate(candidate_source(entry, 104, ALTERNATE[104]), entry)
    default_cost, _ = correct()
    seen = []

    def constant_cost(*args):
        seen.append(args)
        _, compiled = correct(*args)
        return default_cost, compiled

    with pytest.raises(AssertionError, match="maximum weighted cost"):
        run_graph_control(task, judge, constant_cost)
    assert len(seen) == 2
