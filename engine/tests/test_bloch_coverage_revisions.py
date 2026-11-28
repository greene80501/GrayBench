import os
from pathlib import Path

import pytest
from graph_control_support import run_graph_control

from graybench.bloch_coverage_revisions import EQUATOR_RECIPE, SPHERE_RECIPE
from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.circuit_wire import WireError
from graybench.datasets import load_suite
from graybench.evaluation_recipes import recipe_judge
from graybench.extraction import extract
from graybench.identity import canonical
from graybench.mixed_task_conditions import RecipeCondition, task_key
from graybench.providers import adapter

IMAGE = "sha256:" + "c" * 64
RECIPES = {109: EQUATOR_RECIPE, 111: SPHERE_RECIPE}


@pytest.fixture(scope="module", params=["normal", "hard"])
def pinned(request):
    cache_text = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache_text:
        pytest.skip("Exact pinned task cache required")
    cache = Path(cache_text)
    return cache, load_suite(request.param, cache)


def test_revisions_freeze_both_tasks_without_exposing_the_checker(pinned, model):
    cache, tasks = pinned
    originals = tuple(tasks[number] for number in RECIPES)
    routes = {task_key(tasks[n]): RecipeCondition(recipe=recipe) for n, recipe in RECIPES.items()}
    setup = build_setup("Bloch coverage", model, originals, IMAGE, task_conditions=routes)
    restored = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for task, original in zip(restored.tasks(cache), originals, strict=True):
        assert task.source == original
        assert task.public.prompt_format == original.public.prompt_format
        payload, manifest = restored.judge().configuration(task)
        assert manifest["source_task_digest"] == original.digest
        assert manifest["release_eligible"] is False
        assert payload["graph_transport"]["mode"] == "delta-v1"
        own = recipe_judge(task.condition.recipe, image=IMAGE)
        assert own.revise(task.revised) == task.revised
        with pytest.raises(ValueError, match="exact pinned"):
            own.revise(original.model_copy(update={"canonical_solution": "changed"}))
        with pytest.raises(ValueError, match="exact pinned"):
            own.revise(task.revised.model_copy(update={"upstream_test": "def check(): pass"}))
        request = canonical(adapter(model.adapter).prepare(model, task.public, None).body)
        assert canonical(original.canonical_solution)[1:-1] not in request
        assert canonical(task.revised.upstream_test)[1:-1] not in request


@pytest.mark.parametrize("number", RECIPES)
def test_pinned_reference_passes_over_the_graph(pinned, number):
    _, tasks = pinned
    source = tasks[number]
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(source)
    generated = extract(source.canonical_solution, task.public, judge.inner.inner.extraction)
    namespace = {}
    exec(compile(generated.public_prefix + generated.code, "<pinned-reference>", "exec"), namespace)
    assert run_graph_control(task, judge, namespace["circuit"]) == [((), {})]


@pytest.mark.parametrize(
    ("number", "gates"),
    [
        (109, "qc.h(0); qc.p(a, 0)"),
        (109, "qc.h(0); qc.rz(a / 1000, 0)"),
        (109, "qc.h(0); qc.rz((1/2 + 1/3) * a, 0)"),
        (109, "qc.h(0); qc.rz(4 * a, 0); qc.global_phase = pi / 3"),
        (109, "qc.rx(-a / 2, 0); qc.h(0)"),
        (109, "qc.u(pi / 2, 0.2 - 3*a, 2*a, 0)"),
        (109, "qc.r(pi / 2, a, 0)"),
        (109, "qc.ry(pi / 2, 0); qc.rz(a - 0.3, 0); qc.barrier()"),
        (
            109,
            "qc.unitary([[1/sqrt(2), 1/sqrt(2)], [1/sqrt(2), -1/sqrt(2)]], [0]); qc.rz(a, 0)",
        ),
        (111, "qc.ry(a, 0); qc.rz(b, 0)"),
        (111, "qc.ry(a, 0); qc.rx(b, 0)"),
        (111, "qc.u(a, b, a + b, 0)"),
        (111, "qc.r(a, b, 0)"),
        (111, "qc.rx(2*a + b, 0); qc.ry((a-b) / 2 + 0.1, 0)"),
        (111, "qc.u(a, b, 0, 0); qc.rz(a, 0)"),
        (111, "qc.u(a, b, 0, 0); qc.u(pi, b, 0.3-b, 0)"),
        (111, "qc.u(a, b, 0, 0); qc.s(0)"),
    ],
)
def test_alternative_circuits_pass_over_the_graph(pinned, number, gates):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    assert run_graph_control(judge.revise(tasks[number]), judge, circuit_fixture(gates)) == [
        ((), {})
    ]


@pytest.mark.parametrize(
    ("number", "gates", "reason"),
    [
        (109, "qc.h(0)", "real circuit parameters"),
        (109, "qc.ry(a, 0)", "equator"),
        (109, "qc.ry(pi/3, 0); qc.rz(a, 0)", "great circle"),
        (109, "qc.h(0); qc.rz(a.sin(), 0)", "affine"),
        (109, "qc.h(0); qc.rz(a, 0); qc.z(0)", "two unitary"),
        (109, "qc.rz(a, 0); qc.rz(-a, 0)", "rotation sequence"),
        (111, "qc.rz(a, 0); qc.rz(b, 0)", "rotation sequence"),
        (111, "qc.rx(a, 0); qc.rx(b, 0)", "rotation sequence"),
        (111, "qc.rz(a, 0); qc.rx(b, 0)", "rotation sequence"),
        (111, "qc.rx(a+b, 0); qc.ry(2*a+2*b, 0)", "independent"),
        (111, "qc.rx(a*b, 0); qc.ry(b, 0)", "affine"),
        (111, "qc.u(pi/2, a, b, 0)", "rotation sequence"),
        (111, "qc.r(a, b, 0); qc.reset(0)", "supported one-qubit unitary"),
        (111, "qc = QuantumCircuit(2); qc.rx(a, 0); qc.ry(b, 1)", "one qubit"),
        (111, "qc = QuantumCircuit(1, 1); qc.rx(a, 0); qc.ry(b, 0)", "classical"),
    ],
)
def test_false_positives_are_rejected_over_the_graph(pinned, number, gates, reason):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(judge.revise(tasks[number]), judge, circuit_fixture(gates))


def test_symbolic_global_phase_is_outside_the_declared_transport(pinned):
    _, tasks = pinned
    judge = recipe_judge(EQUATOR_RECIPE, image=IMAGE)
    with pytest.raises(WireError, match="finite numeric phase"):
        run_graph_control(
            judge.revise(tasks[109]), judge, circuit_fixture("qc.h(0); qc.global_phase = a")
        )


def circuit_fixture(gates):
    namespace = {}
    source = (
        "from math import pi, sqrt\n"
        "from qiskit import QuantumCircuit\n"
        "from qiskit.circuit import ParameterVector\n"
        "def circuit():\n"
        "    a, b = ParameterVector('angles', 2)\n"
        "    qc = QuantumCircuit(1)\n"
        f"    {gates}\n"
        "    return qc\n"
    )
    exec(compile(source, "<authored-bloch-control>", "exec"), namespace)
    return namespace["circuit"]
