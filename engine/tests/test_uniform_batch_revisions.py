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
from graybench.trusted_observation import observe_check_return, validate_observation

RECIPES = {
    34: "qhe34-trusted-algiers-bell-batch-graph-v1",
    47: "qhe47-trusted-coin-flips-graph-v1",
    48: "qhe48-trusted-random-bytes-graph-v1",
    132: "qhe132-trusted-manila-batches-graph-v1",
}
ARGUMENTS = {
    34: "sample=None",
    47: "samples, sample=None",
    48: "n, sample=None",
    132: "sample=None",
}
IMPORTS = """from collections import Counter
from qiskit import QuantumCircuit
from qiskit.circuit.random import random_circuit
"""
ALTERNATIVE = {
    34: """if sample is not None:
    return {name: dict(Counter(item[0].data.meas.get_bitstrings()))
            for name, item in reversed(list(sample.items()))}
states = {}
for name in ('psi_minus', 'phi_minus', 'psi_plus', 'phi_plus'):
    circuit = QuantumCircuit(2, global_phase=0.2)
    circuit.h(1)
    circuit.cx(1, 0)
    if name.endswith('minus'):
        circuit.z(1)
    if name.startswith('psi'):
        circuit.x(0)
    states[name] = circuit
return states""",
    47: """if sample is not None:
    zeroes = sum(bit == '0' for bit in sample[0].data.meas.get_bitstrings())
    return {'Heads': zeroes, 'Tails': samples - zeroes}
circuit = QuantumCircuit(1)
circuit.ry(1.5707963267948966, 0)
circuit.s(0)
return circuit""",
    48: """if sample is not None:
    return [int(word, 2) for word in sample[0].data.meas.get_bitstrings()]
circuit = QuantumCircuit(8)
uniform = QuantumCircuit(8)
uniform.h(range(8))
uniform.s(2)
circuit.append(uniform.to_gate(), range(8))
return circuit""",
    132: """if sample is not None:
    return [[dict(Counter(pub.data.c.get_bitstrings())) for pub in list(batch)]
            for batch in sample]
circuit = random_circuit(3, 2, seed=17)
circuit.global_phase = 0.42
return [circuit] * 6""",
}
NEGATIVES = [
    (
        34,
        ALTERNATIVE[34].replace("circuit.z(1)", "circuit.z(1) if name == 'phi_minus' else None"),
        "Incorrect Bell state",
    ),
    (47, ALTERNATIVE[47].replace("samples - zeroes", "float(samples - zeroes)"), "integer"),
    (47, ALTERNATIVE[47].replace("1.5707963267948966", "1.5"), "Uniform"),
    (
        48,
        ALTERNATIVE[48].replace(
            "sample[0].data.meas.get_bitstrings()", "sorted(sample[0].data.meas.get_bitstrings())"
        ),
        "ordered",
    ),
    (48, ALTERNATIVE[48].replace("uniform.h(range(8))", "uniform.h(range(7))"), "Uniform"),
    (132, ALTERNATIVE[132].replace("for pub in list(batch)", "for pub in list(batch)[:1]"), "PUB"),
    (132, ALTERNATIVE[132].replace("seed=17", "seed=18"), "seeded circuit"),
    (
        132,
        ALTERNATIVE[132].replace(
            "return [circuit] * 6",
            "prefix = QuantumCircuit(3)\nprefix.z(0)\nreturn [prefix.compose(circuit)] * 6",
        ),
        "seeded circuit",
    ),
]


def compile_answer(answer, entry):
    namespace = {}
    exec(compile(answer, "<authored-sampling>", "exec"), namespace)
    return namespace[entry]


def authored(number, entry, body):
    return IMPORTS + f"def {entry}({ARGUMENTS[number]}):\n" + indent(body + "\n", "    ")


def test_sampling_setup_freezes_public_requests_and_exact_pinned_ancestry(pinned, model):
    cache, records = pinned
    sources = tuple(records[number] for number in RECIPES)
    conditions = Path(__file__).resolve().parents[1] / "examples"
    rows = json.loads((conditions / "qhe-protected-development-conditions.json").read_text())
    setup = build_setup(
        "Uniform and batch sampling",
        model,
        sources,
        IMAGE,
        extraction="unique_entrypoint_fence_v4",
        task_conditions={
            task_key(row): RecipeCondition.model_validate(rows[task_key(row)]) for row in sources
        },
    )
    frozen = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for source, number, task in zip(sources, RECIPES, frozen.tasks(cache), strict=True):
        payload, manifest = frozen.judge().configuration(task)
        judge = recipe_judge(RECIPES[number], image=IMAGE)
        assert payload["trusted_observation_policy"] == manifest["sampler"]["observation_policy"]
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert task.source == source and not manifest["release_eligible"]
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in task.public.prompt
        assert task.public.prompt_format == source.public.prompt_format
        assert judge.revise(task.revised) == task.revised
        prepared = adapter(model.adapter).prepare(model, task.public, frozen.protocol.system_prompt)
        assert prepared.digest == frozen.protocol.request_digests[task_key(task)]
        request = canonical(prepared.body)
        assert b"SAMPLER_SPEC" not in request
        assert canonical(task.revised.upstream_test)[1:-1] not in request
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"canonical_solution": "different"}))
        manifest["sampler"]["packages"]["qiskit"] = "changed"
        assert judge.configuration(task.revised)[1]["sampler"]["packages"]["qiskit"] == "2.4.2"


@pytest.mark.parametrize("number", RECIPES)
def test_sampling_accepts_actual_reference_and_equivalent_preparations(pinned, number):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    result = extract(task.canonical_solution, task.public, "unique_entrypoint_fence_v4")
    assert not result.error
    for answer in (
        result.public_prefix + result.code,
        authored(number, entry, ALTERNATIVE[number]),
    ):
        calls = run_graph_control(task, judge, compile_answer(answer, entry))
        assert len(calls) == (7 if number in (47, 48) else 3)
        if number in (47, 48):
            assert calls[1][0][0] == 1
            first_shot = calls[2][0][1][0].data.meas.get_bitstrings()
            assert len(first_shot) == 1
            assert type(calls[-1][0][1][0].data.meas.get_bitstrings()[0]) is str
        if number == 132:
            assert [len(batch) for batch in calls[-1][0][0]] == [3, 3]


@pytest.mark.parametrize(("number", "body", "reason"), NEGATIVES)
def test_sampling_rejects_wrong_preparations_and_result_decoders(pinned, number, body, reason):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    entry = task.public.entry_point
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(task, judge, compile_answer(authored(number, entry, body), entry))


@pytest.mark.parametrize("number", RECIPES)
def test_sampling_observation_rejects_missing_pubs_wrong_shots_and_calibration(pinned, number):
    from graybench.trusted_observation import SAMPLER_LAYOUTS

    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    payload, _ = judge.configuration(judge.revise(records[number]))
    policy = payload["trusted_observation_policy"]
    width, shots, labels, pubs_per_job = SAMPLER_LAYOUTS[policy]
    calls = 1 + 2 * len(shots)
    exchanges = [{"call": "1" * 64, "response": "2" * 64}] * calls
    jobs = len(labels) // pubs_per_job
    calibration = [
        [[label] * shots[0] for label in labels[i : i + pubs_per_job]]
        for i in range(0, len(labels), pubs_per_job)
    ]
    samples = [calibration]
    samples += [[[["0" * width] * count] * pubs_per_job] * jobs for count in shots]
    assert observe_check_return(policy, samples, calls, exchanges)
    for bad in (
        [samples[0][:-1], *samples[1:]],
        [*samples[:-1], [[pub[:-1] for pub in job] for job in samples[-1]]],
        [[[["1" * width] * shots[0]] * pubs_per_job] * jobs, *samples[1:]],
    ):
        with pytest.raises(ValueError, match="Invalid samples"):
            observe_check_return(policy, bad, calls, exchanges)
    if jobs > 1:
        regrouped = [samples[-1][0] + samples[-1][-1], *samples[-1][1:-1], []]
        with pytest.raises(ValueError, match="Invalid samples"):
            observe_check_return(policy, [*samples[:-1], regrouped], calls, exchanges)
    with pytest.raises(ValueError, match="exchange identities"):
        observe_check_return(policy, samples, calls, exchanges[:-1])
    with pytest.raises(ValueError, match="Unexpected trusted observation"):
        validate_observation(
            policy, "fail", observe_check_return(policy, samples, calls, exchanges)
        )
