import json
import os
from pathlib import Path

import pytest

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.contracts import PublicTask
from graybench.datasets import JudgeTask, load_suite
from graybench.evaluation_recipes import recipe_judge, revised_tasks
from graybench.mixed_task_conditions import RecipeCondition, task_key
from graybench.providers import adapter

RECIPE = "qhe113-barrier-metrics-v1"
IMAGE = os.environ.get("GRAYBENCH_TEST_IMAGE", "sha256:" + "0" * 64)
DOCKER = os.environ.get("GRAYBENCH_DOCKER", "docker")


def task():
    return JudgeTask(
        public=PublicTask(
            suite="hard",
            task_id="qiskitHumanEval/113",
            family_id="qhe/113",
            prompt=(
                "Remove barriers and return depth_before, depth_after and width in a PropertySet."
            ),
            entry_point="calculate_depth_after_barrier_removal",
            prompt_format="standalone_function",
        ),
        canonical_solution="PRIVATE_REFERENCE",
        upstream_test="PRIVATE_TEST",
        upstream_difficulty="fixture",
    )


def test_barrier_recipe_requires_public_revision_before_freezing(model):
    original = task()
    judge = recipe_judge(RECIPE, image=IMAGE)
    with pytest.raises(ValueError):
        judge.configuration(original)
    (revised,) = revised_tasks((original,), judge)
    assert revised.public.digest != original.public.digest
    setup = build_setup("barrier", model, (original,), IMAGE, evaluation_recipe=RECIPE)
    assert setup.protocol.track == "strengthened"
    assert "PRIVATE_" not in setup.model_dump_json()
    assert revised_tasks((revised,), judge) == (revised,)


GOOD = """from qiskit.transpiler import PropertySet, PassManager
from qiskit.transpiler.passes import RemoveBarriers
def calculate_depth_after_barrier_removal(qc):
    return PropertySet(depth_before=qc.depth(),
        depth_after=PassManager(RemoveBarriers()).run(qc).depth(), width=qc.width())
"""
MANUAL = """from qiskit.transpiler import PropertySet
def calculate_depth_after_barrier_removal(qc):
    clean = qc.copy_empty_like()
    for item in qc.data:
        if item.operation.name != 'barrier':
            clean.append(item.operation, item.qubits, item.clbits)
    return PropertySet(depth_before=qc.depth(), depth_after=clean.depth(), width=qc.width())
"""


@pytest.mark.skipif(not os.environ.get("GRAYBENCH_TEST_IMAGE"), reason="Requires immutable image")
@pytest.mark.parametrize(
    "code,outcome",
    [
        (GOOD, "pass"),
        (MANUAL, "pass"),
        (GOOD.replace("return PropertySet(", "return dict("), "fail"),
        (
            "from qiskit.transpiler import PropertySet\n"
            "def calculate_depth_after_barrier_removal(qc):\n"
            "    return PropertySet(depth_before=4,depth_after=4,width=6)",
            "fail",
        ),
        (GOOD.replace("PassManager(RemoveBarriers()).run(qc).depth()", "qc.depth()"), "fail"),
        (GOOD.replace("width=qc.width()", "width=qc.num_qubits"), "fail"),
        (GOOD.replace("width=qc.width()", "width=True"), "fail"),
        (GOOD.replace("width=qc.width()", "width=float(qc.width())"), "fail"),
        (
            GOOD.replace(
                "PassManager(RemoveBarriers()).run(qc).depth()",
                "0",
            ),
            "fail",
        ),
    ],
)
def test_barrier_revision_protected_positive_and_negative_answers(code, outcome):
    judge = recipe_judge(RECIPE, image=IMAGE, docker=DOCKER)
    revised = revised_tasks((task(),), judge)[0]
    result = judge.evaluate(revised, code)
    assert result.outcome == outcome, result
    assert result.evidence["manifest"]["release_eligible"] is False


GRAPH_RECIPE = "qhe113-barrier-metrics-graph-v2"


@pytest.fixture(scope="module", params=("normal", "hard"))
def pinned_barrier(request):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Exact pinned cache required")
    return load_suite(request.param, Path(cache))[113]


def test_default_barrier_condition_freezes_graph_check_without_changing_request(
    model, pinned_barrier
):
    engine = Path(__file__).resolve().parents[1]
    conditions = json.loads(
        (engine / "examples/qhe-protected-development-conditions.json").read_bytes()
    )
    key = task_key(pinned_barrier)
    previous = build_setup(
        "barrier metrics", model, (pinned_barrier,), IMAGE, evaluation_recipe=RECIPE
    )
    current = build_setup(
        "barrier input state",
        model,
        (pinned_barrier,),
        IMAGE,
        task_conditions={key: RecipeCondition.model_validate(conditions[key])},
    )
    cache = Path(os.environ["GRAYBENCH_TEST_CACHE"])
    restored = CampaignSetup.model_validate_json(current.model_dump_json())
    (routed,) = restored.tasks(cache)
    (legacy,) = previous.tasks(cache)
    provider = adapter(model.adapter)
    assert (
        provider.prepare(model, routed.public, None).body
        == provider.prepare(model, legacy.public, None).body
    )
    assert routed.condition.recipe == GRAPH_RECIPE
    assert routed.revised.upstream_test != legacy.upstream_test
    payload, manifest = restored.judge().configuration(routed)
    assert payload["graph_transport"]["mode"] == "snapshot-v1"
    assert manifest["source_task_digest"] == pinned_barrier.digest


def mutating_filter(statement):
    calculate_metrics = MANUAL.replace("    return PropertySet(", "    result = PropertySet(")
    return calculate_metrics + f"    {statement}\n    return result\n"


@pytest.mark.skipif(not os.environ.get("GRAYBENCH_TEST_IMAGE"), reason="Requires immutable image")
@pytest.mark.parametrize(
    ("code", "outcome", "reason"),
    [
        (GOOD, "pass", None),
        (MANUAL, "pass", None),
        (MANUAL.replace("width=qc.width()", "width=qc.num_qubits"), "fail", "Incorrect width"),
        (mutating_filter("qc.data.clear()"), "fail", "Input circuit changed"),
        (mutating_filter("qc.global_phase += 0.5"), "fail", "Input circuit changed"),
        (mutating_filter("qc.metadata['tag'] = 1"), "fail", "Input circuit changed"),
    ],
    ids=("pass-manager", "manual-filter", "wrong-width", "operations", "phase", "metadata"),
)
def test_barrier_graph_grades_metrics_and_preserved_input(pinned_barrier, code, outcome, reason):
    judge = recipe_judge(GRAPH_RECIPE, image=IMAGE, docker=DOCKER)
    (revised,) = revised_tasks((pinned_barrier,), judge)
    result = judge.evaluate(revised, code)
    assert result.outcome == outcome, result
    if reason is not None:
        assert result.evidence["inner"]["detail"] == reason
