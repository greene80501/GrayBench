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
    7: "qhe7-symbolic-rx-graph-v1",
    8: "qhe8-bound-rx-graph-v1",
    13: "qhe13-u-action-graph-v1",
    38: "qhe38-controlled-rotation-graph-v1",
}
SIGNATURES = {7: "", 8: "value=None", 13: "", 38: "theta"}
IMPORTS = """from math import pi
import numpy as np
from qiskit import QuantumCircuit, QuantumRegister
from qiskit.circuit import Parameter
from qiskit.circuit.library import CRYGate
"""
CONTROLS = "qc.h(0); qc.crz(theta, 0, 1); qc.h(1); qc.cry(theta, 1, 0)"
RX8 = "qc.rx(Parameter('theta') if value is None else value, 0)"


def test_rotation_routes_freeze_source_requests_and_checker(pinned, model):
    cache, tasks = pinned
    sources = tuple(tasks[number] for number in RECIPES)
    routes = {
        task_key(tasks[number]): RecipeCondition(recipe=recipe)
        for number, recipe in RECIPES.items()
    }
    setup = build_setup(
        "Rotation conditions",
        model,
        sources,
        IMAGE,
        extraction="unique_entrypoint_fence_v4",
        task_conditions=routes,
    )
    restored = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for routed, source in zip(restored.tasks(cache), sources, strict=True):
        assert routed.source == source
        payload, manifest = restored.judge().configuration(routed)
        assert payload["graph_transport"]["mode"] == "delta-v1"
        limits = payload["graph_limits"]
        contract = manifest["public_contract"]
        assert f"{limits['depth']} graph levels" in contract
        assert f"{limits['nodes']:,} nodes" in contract
        assert f"{limits['edges']:,} edges" in contract
        assert f"{limits['array_bytes'] // 1024} KiB" in contract
        assert routed.public.prompt.count(contract) == 1
        assert manifest["source_task_digest"] == source.digest
        assert manifest["release_eligible"] is False
        assert routed.public.prompt_format == source.public.prompt_format
        judge = recipe_judge(routed.condition.recipe, image=IMAGE)
        assert judge.revise(routed.revised) == routed.revised
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"canonical_solution": "changed"}))
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(routed.revised.model_copy(update={"upstream_test": "def check(): pass"}))
        request = canonical(adapter(model.adapter).prepare(model, routed.public, None).body)
        assert canonical(source.canonical_solution)[1:-1] not in request
        assert canonical(routed.revised.upstream_test)[1:-1] not in request


@pytest.mark.parametrize("number", RECIPES)
def test_pinned_reference_runs_across_graph(pinned, number):
    _, tasks = pinned
    source = tasks[number]
    judge = recipe_judge(RECIPES[number], image=IMAGE, extraction="unique_entrypoint_fence_v4")
    task = judge.revise(source)
    completion = extract(source.canonical_solution, task.public, "unique_entrypoint_fence_v4")
    assert not completion.error
    namespace = {}
    exec(
        compile(completion.public_prefix + completion.code, "<pinned-reference>", "exec"), namespace
    )
    calls = run_graph_control(task, judge, namespace[source.public.entry_point])
    if number == 8:
        assert ((), {}) in calls and ((), {"value": None}) in calls
        values = [kwargs["value"] for _, kwargs in calls if kwargs.get("value") is not None]
        assert 0 in values and min(values) < 0 < max(values)
        assert len(set(values)) >= 6
    elif number == 38:
        values = [args[0] for args, _ in calls]
        assert 0 in values and min(values) < 0 < max(values)
        assert len(set(values)) >= 6
    else:
        assert calls == [((), {})]


@pytest.mark.parametrize(
    ("number", "gates", "wrapper"),
    [
        (7, "theta = Parameter('theta'); qc.rx(2 * theta - theta, 0)", True),
        (8, RX8, True),
        (13, "qc.sdg(0); qc.h(0); qc.s(0)", True),
        (38, "qc = QuantumCircuit(QuantumRegister(2, 'renamed')); " + CONTROLS, False),
        (
            38,
            "qc = QuantumCircuit(QuantumRegister(2, 'named')); "
            "qc.h(1); qc.crz(theta, 1, 0); qc.h(0); qc.cry(theta, 0, 1)",
            True,
        ),
    ],
)
def test_valid_forms_over_the_graph(pinned, number, gates, wrapper):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    run_graph_control(judge.revise(tasks[number]), judge, candidate(number, gates, wrapper=wrapper))


@pytest.mark.parametrize(
    ("number", "gates", "reason"),
    [
        (7, "qc.rx(Parameter('other'), 0)", "theta"),
        (7, "qc.rx(-Parameter('theta'), 0)", "theta"),
        (7, "qc.rx(Parameter('theta'), 0); qc.h(0)", "operation sequence"),
        (8, "qc.rx(Parameter('theta') if value is None else 3*pi/4, 0)", "numeric angle"),
        (8, "qc.rx(Parameter('theta') if not value else value, 0)", "unbound"),
        (8, "qc.rx(Parameter('theta') if value is None else -value, 0)", "numeric angle"),
        (13, "qc.u(pi/2, pi/2, -pi/2, 0)", "rotation action"),
        (13, "qc.u(pi/2, pi/2, pi/2, 0); qc.reset(0)", "unitary gate"),
        (38, CONTROLS.replace("theta", "pi/2"), "numeric angle"),
        (38, CONTROLS.replace("qc.crz(theta, 0, 1)", "qc.crz(theta, 1, 0)"), "operation sequence"),
        (
            38,
            CONTROLS.replace(
                "qc.cry(theta, 1, 0)", "qc.append(CRYGate(theta, ctrl_state=0), [1,0])"
            ),
            "control state",
        ),
        (38, CONTROLS + "; qc.x(0)", "operation sequence"),
    ],
)
def test_wrong_structure_or_angle_fails(pinned, number, gates, reason):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(judge.revise(tasks[number]), judge, candidate(number, gates))


def candidate(number, gates, *, wrapper=False):
    script = authored_completion(number, gates, "make", wrapper=wrapper)
    namespace = {}
    exec(compile(script, "<authored-rotation-control>", "exec"), namespace)
    return namespace["make"]


def authored_completion(number, gates, entry, *, wrapper=False):
    width = 2 if number == 38 else 1
    body = f"qc = QuantumCircuit({width})\n{gates}\n"
    if wrapper:
        wires = "[1, 0]" if number == 38 else "[0]"
        body += (
            "qc.global_phase = 0.27\nwrapped = qc.to_gate()\n"
            f"qc = QuantumCircuit({width})\nqc.barrier()\nqc.append(wrapped, {wires})\n"
        )
    return IMPORTS + f"def {entry}({SIGNATURES[number]}):\n" + indent(body + "return qc\n", "    ")
