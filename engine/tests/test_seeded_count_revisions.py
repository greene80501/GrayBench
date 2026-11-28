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
    1: "qhe1-trusted-bell-counts-graph-v1",
    15: "qhe15-trusted-belem-counts-graph-v1",
    31: "qhe31-trusted-seeded-bell-counts-graph-v1",
    33: "qhe33-trusted-seeded-circuit-batch-graph-v1",
    40: "qhe40-trusted-vector-counts-graph-v1",
    96: "qhe96-trusted-kyoto-counts-graph-v1",
}
IMPORTS = """from collections import Counter
from qiskit import QuantumCircuit
from qiskit.circuit.random import random_circuit
"""
BELL = """if sample is not None:
    return sample[0].data.meas.get_counts()
qc = QuantumCircuit(2)
qc.h(0)
qc.cx(0, 1)
return qc"""
BATCH = """if sample is not None:
    return [pub.data.c.get_counts() for pub in sample]
return tuple(random_circuit(2, 2, seed=seed) for seed in (0, 1))"""
VECTOR = """if sample is not None:
    return sample[0].data.meas.get_counts()
qc = QuantumCircuit(3)
qc.initialize(desired_vector, range(3))
return qc"""
BODIES = {number: BELL for number in (1, 15, 31, 96)} | {33: BATCH, 40: VECTOR}
ALTERNATIVE = {
    number: BELL.replace(
        "qc.h(0)\nqc.cx(0, 1)", "qc.h(1)\nqc.cx(1, 0)\nqc.global_phase = .23"
    ).replace(
        "sample[0].data.meas.get_counts()", "dict(Counter(sample[0].data.meas.get_bitstrings()))"
    )
    for number in (1, 15, 31, 96)
}
ALTERNATIVE[33] = BATCH.replace(
    "random_circuit(2, 2, seed=seed)", "random_circuit(2, 2, seed=seed).decompose(reps=1)"
)
ALTERNATIVE[40] = VECTOR.replace("qc.initialize", "qc.prepare_state")
WRONG = {number: BELL.replace("return qc", "qc.z(1)\nreturn qc") for number in (1, 15, 31, 96)}
WRONG[33] = BATCH.replace("for seed in (0, 1)", "for seed in (0, 0)")
WRONG[40] = VECTOR.replace("desired_vector, range", "[abs(v) for v in desired_vector], range")


def authored(number, entry, body):
    args = "desired_vector=None, sample=None" if number == 40 else "sample=None"
    return IMPORTS + f"def {entry}({args}):\n" + indent(body + "\n", "    ")


def implementation(number, body):
    namespace = {}
    exec(
        compile(authored(number, "candidate", body), "<authored-count-control>", "exec"), namespace
    )
    return namespace["candidate"]


def required_sampler():
    pytest.importorskip("qiskit_aer")
    pytest.importorskip("qiskit_ibm_runtime")


def test_conditions_freeze_source_and_observation(pinned, model):
    cache, records = pinned
    sources = tuple(records[number] for number in RECIPES)
    map_path = (
        Path(__file__).resolve().parents[1]
        / "examples"
        / ("qhe-protected-development-conditions.json")
    )
    routes = json.loads(map_path.read_text(encoding="utf-8"))
    setup = build_setup(
        "Seeded counts",
        model,
        sources,
        IMAGE,
        extraction="unique_entrypoint_fence_v4",
        task_conditions={
            task_key(source): RecipeCondition.model_validate(routes[task_key(source)])
            for source in sources
        },
    )
    frozen = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for number, source, task in zip(RECIPES, sources, frozen.tasks(cache), strict=True):
        payload, manifest = frozen.judge().configuration(task)
        judge = recipe_judge(RECIPES[number], image=IMAGE)
        assert task.source == source
        assert judge.revise(task.revised) == task.revised
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in task.public.prompt
        assert not manifest["release_eligible"]
        assert (
            payload["trusted_observation_policy"] == manifest["inner"]["trusted_observation_policy"]
        )
        assert not extract(
            task.revised.canonical_solution, task.public, "unique_entrypoint_fence_v4"
        ).error
        request = canonical(adapter(model.adapter).prepare(model, task.public, None).body)
        assert canonical(task.revised.upstream_test)[1:-1] not in request
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"canonical_solution": "changed"}))


@pytest.mark.parametrize("number", RECIPES)
def test_actual_pipeline_accepts_equivalent_controlled_inputs(pinned, number):
    required_sampler()
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    call_count = 11 if number == 40 else 3
    task = judge.revise(records[number])
    completion = extract(task.canonical_solution, task.public, "unique_entrypoint_fence_v4")
    namespace = {}
    exec(compile(completion.public_prefix + completion.code, "<reference>", "exec"), namespace)
    for candidate in (
        namespace[task.public.entry_point],
        implementation(number, ALTERNATIVE[number]),
    ):
        calls = run_graph_control(task, judge, candidate)
        assert len(calls) == call_count
        assert calls[0][0][-1][0].data is not None


@pytest.mark.parametrize("number", RECIPES)
def test_wrong_action_or_seed_fails_before_sampling_candidate_preparation(pinned, number):
    required_sampler()
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    with pytest.raises(AssertionError, match="state|operator"):
        run_graph_control(
            judge.revise(records[number]), judge, implementation(number, WRONG[number])
        )


@pytest.mark.parametrize(
    ("number", "body", "reason"),
    [
        (1, "return {'00': 500, '11': 500}", "counts"),
        (
            31,
            BELL.replace(
                "sample[0].data.meas.get_counts()",
                "{k: float(v) for k, v in sample[0].data.meas.get_counts().items()}",
            ),
            "integer",
        ),
        (33, BATCH.replace("for pub in sample", "for pub in list(sample)[::-1]"), "counts"),
    ],
)
def test_count_formatter_has_to_use_the_trusted_result(pinned, number, body, reason):
    required_sampler()
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(judge.revise(records[number]), judge, implementation(number, body))


def test_count_replay_checks_shape_and_total_shots():
    from graybench.trusted_observation import observe_check_return

    policy = "qhe-two-qubit-1000-counts-v1"
    batches = [[["01"] * 1000], [["00"] * 503 + ["11"] * 497]]
    exchanges = [{"call": "a" * 64, "response": "b" * 64} for _ in range(3)]
    assert (
        observe_check_return(policy, batches, 3, exchanges)["trusted_observation"]["samples"]
        == batches
    )
    batches[1][0].pop()
    with pytest.raises(ValueError, match="observation"):
        observe_check_return(policy, batches, 3, exchanges)
