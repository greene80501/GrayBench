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

RECIPES = {37: "qhe37-trusted-bv-sampling-graph-v1", 75: "qhe75-trusted-shot-bools-graph-v1"}
ARGS = {37: "s, sample=None", 75: "circuit, sample"}
IMPORTS = "from qiskit import QuantumCircuit\nfrom qiskit.primitives import StatevectorSampler\n"
BV = """if sample is not None:
    return [sample[0].data.meas.get_bitstrings(), sample]
width = len(s)
qc = QuantumCircuit(width + 1)
qc.x(width)
qc.h(range(width + 1))
for wire, bit in enumerate(reversed(s)):
    if bit == '1':
        qc.cx(wire, width)
qc.h(range(width))
return qc"""
BOOLS = """data = sample[0].data
answer = [False] * circuit.num_clbits
for register in circuit.cregs:
    bits = data[register.name].get_bitstrings()[0][::-1]
    for clbit, value in zip(register, bits, strict=True):
        answer[circuit.find_bit(clbit).index] = value == '1'
return answer"""
BV_ALTERNATIVE = BV.replace(
    "qc.h(range(width))\nreturn qc",
    "qc.h(range(width))\nqc.h(width)\nqc.global_phase = 0.27\nreturn qc",
)
BOOLS_ALTERNATIVE = """data = sample[0].data
fields = {r.name: int(data[r.name].get_bitstrings()[0], 2) for r in circuit.cregs}
answer = []
for bit in circuit.clbits:
    (register, index), = circuit.find_bit(bit).registers
    answer.append(bool(fields[register.name] & (1 << index)))
return answer"""
BV_DIRECT = (
    BV[: BV.index("width =")]
    + """qc = QuantumCircuit(len(s) + 1)
for wire, bit in enumerate(reversed(s)):
    if bit == '1':
        qc.x(wire)
return qc"""
)
BV_FAKE_RESULT = BV.replace(
    "return [sample[0].data.meas.get_bitstrings(), sample]",
    "from copy import deepcopy\n"
    "    return [sample[0].data.meas.get_bitstrings(), deepcopy(sample)]",
)
BV_MUTATE_RESULT = BV.replace(
    "return [sample[0].data.meas.get_bitstrings(), sample]",
    "sample.metadata['edited'] = True\n    return [sample[0].data.meas.get_bitstrings(), sample]",
)
BV_ECHO = BV.replace(
    "return [sample[0].data.meas.get_bitstrings(), sample]", "return [[s], sample]"
)
BV_DIVERGENT_RESULT = BV.replace(
    "return [sample[0].data.meas.get_bitstrings(), sample]",
    "from copy import deepcopy\n"
    "    data = sample[0].data\n"
    "    data._data['meas'] = deepcopy(data.meas)\n"
    "    return [data.meas.get_bitstrings(), sample]",
)
BOOLS_IGNORE_SAMPLE = (
    """data = StatevectorSampler(seed=1).run([circuit], shots=1).result()
sample = data
"""
    + BOOLS
)


def authored(number, entry, body):
    return IMPORTS + f"def {entry}({ARGS[number]}):\n" + indent(body + "\n", "    ")


def implementation(number, body):
    namespace = {}
    exec(
        compile(authored(number, "candidate", body), "<authored-sampling-control>", "exec"),
        namespace,
    )
    return namespace["candidate"]


def checker(task):
    namespace = {}
    exec(compile(task.upstream_test, "<trusted-sampling-check>", "exec"), namespace)
    return namespace


def test_sampling_conditions_freeze_and_keep_pinned_ancestry(pinned, model):
    cache, records = pinned
    sources = tuple(records[number] for number in RECIPES)
    example = Path(__file__).resolve().parents[1] / "examples"
    conditions = json.loads(
        (example / "qhe-protected-development-conditions.json").read_text(encoding="utf-8")
    )
    setup = build_setup(
        "sampling conditions",
        model,
        sources,
        IMAGE,
        extraction="unique_entrypoint_fence_v4",
        task_conditions={
            task_key(task): RecipeCondition.model_validate(conditions[task_key(task)])
            for task in sources
        },
    )
    frozen = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for source, number, task in zip(sources, RECIPES, frozen.tasks(cache), strict=True):
        payload, manifest = frozen.judge().configuration(task)
        judge = recipe_judge(RECIPES[number], image=IMAGE)
        assert judge.revise(task.revised) == task.revised
        assert task.source == source and not manifest["release_eligible"]
        assert (
            payload["trusted_observation_policy"] == manifest["inner"]["trusted_observation_policy"]
        )
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in task.public.prompt
        extracted = extract(
            task.revised.canonical_solution, task.public, "unique_entrypoint_fence_v4"
        )
        assert not extracted.error
        request = canonical(adapter(model.adapter).prepare(model, task.public, None).body)
        assert canonical(task.revised.upstream_test)[1:-1] not in request
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"canonical_solution": "different"}))
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(task.revised.model_copy(update={"upstream_test": "different"}))


@pytest.mark.parametrize("answer", [BV, BV_ALTERNATIVE], ids=["standard", "ancilla-unitary"])
def test_bv_coherent_action_and_result_controls(pinned, answer):
    from qiskit.primitives import StatevectorSampler

    _, records = pinned
    task = recipe_judge(RECIPES[37], image=IMAGE).revise(records[37])
    scope = checker(task)
    scope["sample_bv"] = lambda circuit: (
        StatevectorSampler(seed=42).run([circuit], shots=1).result()
    )
    observed = scope["check"](implementation(37, answer))
    assert observed[0] in {"10", "11"}
    assert observed[1:] == [f"{i:0{n}b}" for n in range(1, 5) for i in range(1 << n)]


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        pytest.param(BV_DIRECT, "Bernstein", id="direct-write"),
        pytest.param(BV_FAKE_RESULT, "same sampler result", id="replacement"),
        pytest.param(BV_MUTATE_RESULT, "changed the sampler result", id="mutation"),
        pytest.param(BV_ECHO, "bitstrings", id="echo-secret"),
        pytest.param(BV_DIVERGENT_RESULT, "changed the sampler result", id="divergent-result"),
        pytest.param(BV.replace("reversed(s)", "s"), "Bernstein", id="reversed"),
    ],
)
def test_bv_rejects_wrong_action_and_fabricated_sample(pinned, answer, reason):
    from qiskit.primitives import StatevectorSampler

    _, records = pinned
    task = recipe_judge(RECIPES[37], image=IMAGE).revise(records[37])
    scope = checker(task)
    scope["sample_bv"] = lambda circuit: (
        StatevectorSampler(seed=42).run([circuit], shots=1).result()
    )
    with pytest.raises(AssertionError, match=reason):
        scope["check"](implementation(37, answer))


@pytest.mark.parametrize(
    "answer", [BOOLS, BOOLS_ALTERNATIVE], ids=["register-bits", "integer-masks"]
)
def test_bool_conversion_uses_global_classical_bit_order(pinned, answer):
    _, records = pinned
    judge = recipe_judge(RECIPES[75], image=IMAGE)
    calls = run_graph_control(judge.revise(records[75]), judge, implementation(75, answer))
    assert len(calls) == 12
    assert calls[0][0][0] == calls[1][0][0]
    assert (
        calls[0][0][1][0].data.flag.get_bitstrings() != calls[1][0][1][0].data.flag.get_bitstrings()
    )
    assert any(len(args[0].cregs) > 1 for args, _ in calls)


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        pytest.param(BOOLS.replace("return answer", "return answer[::-1]"), "order", id="reversed"),
        pytest.param(
            BOOLS.replace("return answer", "return list(map(int, answer))"), "bool", id="ints"
        ),
        pytest.param(BOOLS_IGNORE_SAMPLE, "order", id="resample"),
        pytest.param(
            BOOLS.replace(
                "for clbit, value in zip(register, bits, strict=True):",
                "ordered = sorted(register, key=lambda bit: circuit.find_bit(bit).index)\n"
                "    for clbit, value in zip(ordered, bits, strict=True):",
            ),
            "order",
            id="sorted-register-indices",
        ),
    ],
)
def test_wrong_bool_conversion_is_rejected(pinned, answer, reason):
    _, records = pinned
    judge = recipe_judge(RECIPES[75], image=IMAGE)
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(judge.revise(records[75]), judge, implementation(75, answer))


@pytest.mark.parametrize(
    "policy,calls", [("qhe37-bv-shots-v1", 61), ("qhe75-readout-shots-v1", 12)]
)
def test_sampling_evidence_binds_every_completed_graph_exchange(policy, calls):
    from graybench.identity import identity
    from graybench.upstream_evidence import validate_terminal_observation

    if calls == 61:
        samples = ["10", *(f"{i:0{n}b}" for n in range(1, 5) for i in range(1 << n))]
    else:
        samples = [
            {"bits_by_index": "111", "register_bitstrings": {"flag": "1", "out": "11"}},
            {"bits_by_index": "001", "register_bitstrings": {"flag": "0", "out": "10"}},
            *[
                {"bits_by_index": "0" * n, "register_bitstrings": {"readout": "0" * n}}
                for n in range(1, 10)
            ],
            {"bits_by_index": "100", "register_bitstrings": {"alpha": "10", "beta": "0"}},
        ]
    terminal = {
        "outcome": "pass",
        "evidence": {"calls": calls, "trusted_observation": {"schema": policy, "samples": samples}},
    }
    transcript = []
    for i in range(1, calls + 1):
        call = {"kind": "call", "sequence": i, "graph": {}}
        response = {
            "sequence": i,
            "outcome": "returned",
            "response": {"protocol": 4, "sequence": i, "exception": None, "graph": {}},
        }
        transcript.append(
            {
                "call": identity(call),
                "response": identity(response),
                "call_data": call,
                "response_data": response,
            }
        )
    terminal["evidence"]["trusted_observation"]["exchanges"] = [
        {"call": row["call"], "response": row["response"]} for row in transcript
    ]
    validate_terminal_observation(policy, terminal, transcript)
    with pytest.raises(ValueError, match="graph call"):
        validate_terminal_observation(policy, terminal, transcript[:-1])
    transcript[-2], transcript[-1] = transcript[-1], transcript[-2]
    with pytest.raises(ValueError, match="graph call"):
        validate_terminal_observation(policy, terminal, transcript)
    transcript[-2], transcript[-1] = transcript[-1], transcript[-2]
    transcript[-1]["call_data"]["graph"]["spliced"] = True
    transcript[-1]["call"] = identity(transcript[-1]["call_data"])
    with pytest.raises(ValueError, match="exchange"):
        validate_terminal_observation(policy, terminal, transcript)
