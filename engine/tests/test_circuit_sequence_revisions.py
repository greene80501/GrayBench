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
    44: "qhe44-tensor-action-graph-v1",
    69: "qhe69-controlled-s-sequence-graph-v1",
    70: "qhe70-fredkin-sequence-graph-v1",
    71: "qhe71-controlled-root-x-sequence-graph-v1",
    87: "qhe87-delay-sequence-graph-v1",
    130: "qhe130-inverse-action-graph-v1",
}
IMPORTS = """from math import pi
from qiskit import QuantumCircuit, QuantumRegister
from qiskit.circuit.library import CSGate, CSXGate
"""
INVERSE = "qc.cx(1, 3); qc.h(1); qc.cx(2, 4); qc.h(2)"
ACCEPTED = {
    44: "qc.cry(0.2, 1, 2); qc.x(0)",
    69: "qc.h(0); qc.cp(pi/2, 1, 0); qc.h(1); qc.cp(-pi/2, 0, 1)",
    70: "qc.h(0); qc.cswap(0, 2, 1); qc.h(1); qc.csdg(1, 0)",
    71: "qc.h(0); qc.append(CSXGate(), [0, 1]); qc.h(1)",
    87: "qc = QuantumCircuit(QuantumRegister(1, 'timed')); qc.h(0); qc.delay(100, 0); qc.h(0)",
    130: INVERSE + "; qc.cx(0, n-1); qc.cx(0, n-1)",
}
WRONG = {
    44: "qc.x(0)",
    69: "qc.h(0); qc.csdg(0, 1); qc.h(1); qc.cs(1, 0)",
    70: "qc.h(0); qc.cswap(2, 0, 1); qc.h(1); qc.csdg(1, 0)",
    71: "qc.h(0); qc.csx(1, 0); qc.h(1)",
    87: "qc.h(0); qc.delay(100, 0); qc.h(0); qc.x(0)",
    130: "qc = QuantumCircuit(5); qc.cx(2, 4); qc.cx(1, 3); qc.h(2); qc.h(1)",
}


def test_sequence_routes_bind_exact_task_and_request(pinned, model):
    cache, pinned_tasks = pinned
    tasks = tuple(pinned_tasks[n] for n in RECIPES)
    routes = {
        task_key(task): RecipeCondition(recipe=RECIPES[n])
        for n, task in zip(RECIPES, tasks, strict=True)
    }
    setup = build_setup(
        "Circuit sequence conditions",
        model,
        tasks,
        IMAGE,
        extraction="unique_entrypoint_fence_v4",
        task_conditions=routes,
    )
    frozen = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for task, original in zip(frozen.tasks(cache), tasks, strict=True):
        assert task.source == original
        assert task.public.prompt_format == original.public.prompt_format
        payload, manifest = frozen.judge().configuration(task)
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert "128 graph levels" in manifest["public_contract"]
        assert manifest["public_contract"] in task.public.prompt
        assert manifest["source_task_digest"] == original.digest
        assert not manifest["release_eligible"]
        own = recipe_judge(task.condition.recipe, image=IMAGE)
        assert own.revise(task.revised) == task.revised
        with pytest.raises(ValueError, match="exact pinned"):
            own.revise(original.model_copy(update={"canonical_solution": "changed"}))
        with pytest.raises(ValueError, match="exact pinned"):
            own.revise(task.revised.model_copy(update={"upstream_test": "def check(): pass"}))
        body = canonical(adapter(model.adapter).prepare(model, task.public, None).body)
        assert canonical(original.canonical_solution)[1:-1] not in body
        assert canonical(task.revised.upstream_test)[1:-1] not in body


@pytest.mark.parametrize("number", RECIPES)
def test_pinned_reference_and_equivalent_over_graph(pinned, number):
    _, tasks = pinned
    source = tasks[number]
    judge = recipe_judge(RECIPES[number], image=IMAGE, extraction="unique_entrypoint_fence_v4")
    task = judge.revise(source)
    code = extract(source.canonical_solution, task.public, "unique_entrypoint_fence_v4")
    assert not code.error
    expected = [((n,), {}) for n in (5, 6, 7, 8)] if number == 130 else [((), {})]
    assert (
        run_graph_control(
            task, judge, compile_candidate(code.public_prefix + code.code, task.public.entry_point)
        )
        == expected
    )
    alternate = authored_completion(number, ACCEPTED[number], task.public.entry_point, wrapped=True)
    assert (
        run_graph_control(task, judge, compile_candidate(alternate, task.public.entry_point))
        == expected
    )


def test_tensor_accepts_permuted_wrapper_operands(pinned):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[44], image=IMAGE)
    task = judge.revise(tasks[44])
    gates = (
        "inner = QuantumCircuit(3)\n"
        "inner.cry(0.2, 1, 0)\n"
        "inner.x(2)\n"
        "qc.append(inner.to_gate(), [2, 1, 0])"
    )
    entry = task.public.entry_point
    code = authored_completion(44, gates, entry)
    assert run_graph_control(task, judge, compile_candidate(code, entry)) == [((), {})]


@pytest.mark.parametrize(
    ("number", "gates", "reason"),
    [
        *[
            (n, WRONG[n], "qubit count" if n == 130 else "sequence" if n == 87 else "action")
            for n in RECIPES
        ],
        (44, "qc.cry(-0.2, 1, 2); qc.x(0)", "action"),
        (44, "qc.cry(0.2, 0, 1); qc.x(2)", "action"),
        (69, "qc.h(0); qc.cp(-pi/2, 0, 1); qc.h(1); qc.csdg(1, 0)", "action"),
        (71, "qc.h(0); qc.cx(0, 1); qc.h(1)", "action"),
        (87, "qc.h(0); qc.delay(100, 0, unit='ns'); qc.h(0)", "100 dt"),
        (130, INVERSE + "; qc.z(0)", "action"),
        (130, INVERSE + "; qc.x(n-1)", "action"),
    ],
)
def test_wrong_circuits_fail(pinned, number, gates, reason):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(tasks[number])
    code = authored_completion(number, gates, task.public.entry_point)
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(task, judge, compile_candidate(code, task.public.entry_point))


def compile_candidate(code, entry):
    namespace = {}
    exec(compile(code, "<authored-circuit-sequence>", "exec"), namespace)
    return namespace[entry]


def authored_completion(number, gates, entry, *, wrapped=False):
    width = {44: "3", 69: "2", 70: "3", 71: "2", 87: "1", 130: "n"}[number]
    argument = "n" if number == 130 else ""
    body = f"qc = QuantumCircuit({width})\n{gates}\n"
    if wrapped:
        body += (
            "qc.barrier()\nqc.global_phase = 0.371\nwrapped = qc.to_instruction()\n"
            f"qc = QuantumCircuit({width})\nqc.append(wrapped, list(range({width})))\n"
        )
    return IMPORTS + f"def {entry}({argument}):\n" + indent(body + "return qc\n", "    ")
