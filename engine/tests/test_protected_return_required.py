"""Required-return recipes distinguish a candidate exception from a wire limitation."""

import os
from pathlib import Path
from textwrap import indent

import pytest

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.datasets import load_suite
from graybench.evaluation_recipes import recipe_judge
from graybench.mixed_task_conditions import RecipeCondition, task_key

CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
RUNTIME_IMAGE = os.environ.get("GRAYBENCH_TEST_IMAGE")
PLAN_IMAGE = "sha256:" + "a" * 64
CASES = (
    (
        11,
        "qhe11-statevector-action-graph-v1",
        "qhe11-statevector-action-graph-v2",
        "circuit",
        "from qiskit.quantum_info import Statevector\nreturn Statevector.from_instruction(circuit)",
    ),
    (
        22,
        "qhe22-auckland-alap-schedule-graph-v1",
        "qhe22-auckland-alap-schedule-graph-v2",
        "circuit=None",
        None,
    ),
    (
        29,
        "qhe29-athens-layout-figure-graph-v1",
        "qhe29-athens-layout-figure-graph-v2",
        "physical=(0, 1)",
        None,
    ),
    (
        103,
        "qhe103-fake-operation-catalog-graph-v1",
        "qhe103-fake-operation-catalog-graph-v2",
        "operation_name='ecr'",
        "import inspect\nfrom qiskit_ibm_runtime import fake_provider\n"
        "base = fake_provider.fake_backend.FakeBackendV2\n"
        "return [name for name, cls in inspect.getmembers(fake_provider, inspect.isclass) "
        "if cls is not base and issubclass(cls, base) and operation_name in cls().operation_names]",
    ),
)


@pytest.mark.skipif(not CACHE, reason="Pinned dataset required")
@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize("number,original,revised,_,_correct", CASES)
def test_required_return_condition_versions_judging_with_the_same_model_input(
    model, suite, number, original, revised, _, _correct
):
    cache = Path(CACHE)
    source = load_suite(suite, cache)[number]
    old = build_setup(
        "required-return-original",
        model,
        (source,),
        PLAN_IMAGE,
        task_conditions={task_key(source): RecipeCondition(recipe=original)},
    )
    new = build_setup(
        "required-return-revision",
        model,
        (source,),
        PLAN_IMAGE,
        task_conditions={task_key(source): RecipeCondition(recipe=revised)},
    )
    restored = CampaignSetup.model_validate_json(new.model_dump_json())
    (new_task,) = restored.tasks(cache)
    (old_task,) = old.tasks(cache)
    old_payload, _ = old.judge().configuration(old_task)
    new_payload, manifest = restored.judge().configuration(new_task)
    assert old_task.revised == new_task.revised
    assert old.protocol.request_digests == restored.protocol.request_digests
    assert old.protocol.judge_digest != restored.protocol.judge_digest
    assert "graph_call_exception_policy" not in old_payload
    assert new_payload["graph_call_exception_policy"] == "return-required-v1"
    assert manifest["inner"]["graph_call_exception_policy"] == "return-required-v1"
    if number in (22, 29):
        explicit = recipe_judge(
            original, image=PLAN_IMAGE, graph_call_exception_policy="return-required-v1"
        )
        payload, _ = explicit.configuration(old_task.revised)
        assert payload["graph_call_exception_policy"] == "return-required-v1"
        with pytest.raises(ValueError, match="return policy"):
            recipe_judge(revised, image=PLAN_IMAGE, graph_call_exception_policy=None)


@pytest.mark.skipif(not CACHE or not RUNTIME_IMAGE, reason="Pinned image and dataset required")
@pytest.mark.parametrize("suite", ("normal", "hard"))
@pytest.mark.parametrize("number,original,revised,arguments,correct", CASES)
def test_required_return_condition_grades_the_candidate_call(
    suite, number, original, revised, arguments, correct
):
    source = load_suite(suite, Path(CACHE))[number]
    original_judge = recipe_judge(original, image=RUNTIME_IMAGE)
    revised_judge = recipe_judge(revised, image=RUNTIME_IMAGE)
    task = revised_judge.revise(source)
    header = "" if suite == "normal" else f"def {source.public.entry_point}({arguments}):\n"
    raising = header + "    raise AttributeError('authored candidate error')\n"

    assert original_judge.evaluate(task, raising).outcome == "unsupported"
    result = revised_judge.evaluate(task, raising)
    assert result.outcome == "candidate_error"
    assert "Candidate call raised before returning a value" in result.evidence["inner"]["detail"]
    assert revised_judge.evaluate(task, header + "    return object()\n").outcome == "unsupported"
    answer = task.canonical_solution if correct is None else header + indent(correct, "    ") + "\n"
    assert revised_judge.evaluate(task, answer).outcome == "pass"
