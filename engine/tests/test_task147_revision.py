import json
import os
from pathlib import Path
from textwrap import indent

import pytest
from provider_fixtures import fixture_settings

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.datasets import load_suite
from graybench.evaluation_recipes import recipe_judge
from graybench.graph_anchors import PublicAnchorRegistry
from graybench.graph_delta import DeltaGraphArena
from graybench.graph_limits import GraphLimits
from graybench.graph_rpc import validate_root_shapes
from graybench.graph_wire import GraphArena
from graybench.identity import canonical
from graybench.providers import BUILTINS, adapter

TRACK = "qhe147-controlled-y-graph-v1"
IMAGE = "sha256:" + "a" * 64
CANONICAL = "qc.append(YGate().control(4), range(5))\nreturn qc"
FIXED = "qc = QuantumCircuit(6)\nqc.h([0, 4, 5])\n" + CANONICAL
CONJUGATED_X = "qc.sdg(4)\nqc.mcx([0, 1, 2, 3], 4)\nqc.s(4)\nreturn qc"


@pytest.fixture(scope="module", params=["normal", "hard"])
def pinned(request):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Pinned QHE cache is required")
    return next(
        task
        for task in load_suite(request.param, Path(cache))
        if task.public.task_id == "qiskitHumanEval/147"
    )


def authored_namespace(task, body):
    header = (
        task.public.prompt
        if task.public.suite == "normal"
        else "from qiskit import QuantumCircuit\n"
        "from qiskit.circuit.library import YGate\n"
        "def mcy(qc):\n"
    )
    namespace = {}
    exec(compile(header + "\n" + indent(body, "    ") + "\n", "<authored>", "exec"), namespace)
    return namespace


def test_pinned_check_accepts_a_fixed_answer(pinned):
    pytest.importorskip("qiskit")
    namespace = authored_namespace(pinned, FIXED)
    exec(compile(pinned.upstream_test, "<pinned>", "exec"), namespace)
    if pinned.public.suite == "normal":
        namespace["check"](namespace["mcy"])
    assert namespace["mcy"](namespace["QuantumCircuit"](5)).num_qubits == 6


def test_plan_freezes_new_prompt_and_exact_source(pinned, model):
    judge = recipe_judge(TRACK, image=IMAGE)
    revision = judge.revise(pinned)
    assert revision.public.suite == pinned.public.suite
    assert revision.public.family_id == pinned.public.family_id
    assert revision.public.prompt_format == pinned.public.prompt_format
    assert judge.revise(revision) == revision
    assert "five through seven qubits" in revision.public.prompt
    assert "global phase" in revision.public.prompt
    assert "1e-10" in revision.public.prompt
    with pytest.raises(ValueError, match="Revise"):
        judge.configuration(pinned)
    for task in (pinned, revision):
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(task.model_copy(update={"upstream_test": "def check(candidate): pass"}))

    setup = build_setup("task-147-control", model, (pinned,), IMAGE, evaluation_recipe=TRACK)
    restored = CampaignSetup.model_validate_json(setup.model_dump_json())
    assert restored.tasks(Path(os.environ["GRAYBENCH_TEST_CACHE"])) == (revision,)
    payload, manifest = restored.judge().configuration(revision)
    assert payload["graph_transport"]["mode"] == "delta-v1"
    assert payload["graph_transport"]["wire_bytes"] == 16 * 1024 * 1024
    assert manifest["source_task_digest"] == pinned.digest
    assert manifest["release_eligible"] is False
    for name in BUILTINS:
        spec = model.model_copy(
            update={
                "adapter": name,
                "settings": fixture_settings(name),
                "base_url": "http://localhost:11434"
                if name == "ollama"
                else "https://example.test",
            }
        )
        request = adapter(name).prepare(spec, revision.public, None)
        body = json.dumps(request.body)
        assert json.dumps(revision.public.prompt)[1:-1] in body
        assert json.dumps(revision.upstream_test)[1:-1] not in body
        assert json.dumps(pinned.canonical_solution)[1:-1] not in body


def evaluate(pinned, body, *, graph):
    judge = recipe_judge(TRACK, image=IMAGE)
    revision = judge.revise(pinned)
    checker = {}
    exec(compile(revision.upstream_test, "<trusted>", "exec"), checker)
    answer = authored_namespace(revision, body)["mcy"]
    calls = []
    if graph:
        payload, _ = judge.configuration(revision)
        limits = GraphLimits.from_record(payload["graph_limits"])
        anchors = PublicAnchorRegistry.capture()
        oracle, worker = (
            DeltaGraphArena(
                GraphArena(side=side, session="task147-probe", limits=limits, anchors=anchors),
                wire_limit=limits.message_bytes,
            )
            for side in ("judge", "candidate")
        )

        def call(circuit):
            calls.append(circuit.num_qubits)
            sequence = len(calls)
            wire = oracle.snapshot({"args": (circuit,), "kwargs": {}}, sequence=sequence)
            request = worker.prepare(json.loads(canonical(wire)), sequence=sequence)
            validate_root_shapes(request.snapshot)
            arguments = worker.commit(request)
            result = answer(*arguments["args"])
            wire = worker.snapshot(
                {**arguments, "result": result, "exception_args": None}, sequence=sequence
            )
            response = oracle.prepare(json.loads(canonical(wire)), sequence=sequence)
            validate_root_shapes(response.snapshot, response=True, raised=None)
            return oracle.commit(response)["result"]
    else:

        def call(circuit):
            calls.append(circuit.num_qubits)
            return answer(circuit)

    checker["check"](call)
    return calls


@pytest.mark.parametrize(
    "body",
    [
        CANONICAL,
        CONJUGATED_X,
        "from qiskit import QuantumCircuit\n"
        "out = QuantumCircuit(qc.num_qubits)\n"
        "out.compose(qc, inplace=True)\n"
        "out.append(YGate().control(4), range(5))\nreturn out",
        "block = QuantumCircuit(5)\nblock.sdg(4)\nblock.mcx([0, 1, 2, 3], 4)\nblock.s(4)\n"
        "qc.append(block.to_gate(label='alternative'), range(5))\nreturn qc",
    ],
    ids=["controlled-y", "conjugated-x", "copied", "nested-decomposition"],
)
def test_valid_alternatives_cross_the_graph_for_all_widths(pinned, body):
    pytest.importorskip("qiskit")
    widths = evaluate(pinned, body, graph=True)
    assert set(widths) == {5, 6, 7}
    assert all(widths.count(width) >= 2 for width in (5, 6, 7))


@pytest.mark.parametrize(
    "body,reason",
    [
        (FIXED, "Incorrect controlled-Y action"),
        ("return qc", "Incorrect controlled-Y action"),
        ("qc.mcx([0, 1, 2, 3], 4)\nreturn qc", "Incorrect controlled-Y action"),
        ("qc.append(YGate().control(3), [0, 1, 2, 4])\nreturn qc", "Incorrect controlled-Y action"),
        (
            "qc.append(YGate().control(4, ctrl_state=7), range(5))\nreturn qc",
            "Incorrect controlled-Y action",
        ),
        (
            "import math\nfrom qiskit.circuit.library import RYGate\n"
            "qc.append(RYGate(math.pi).control(4), range(5))\nreturn qc",
            "Incorrect controlled-Y action",
        ),
        (
            "out = QuantumCircuit(qc.num_qubits)\nout.append(YGate().control(4), range(5))\n"
            "return out",
            "Incorrect controlled-Y action",
        ),
        (
            "out = QuantumCircuit(qc.num_qubits)\nout.append(YGate().control(4), range(5))\n"
            "out.compose(qc, inplace=True)\nreturn out",
            "Incorrect controlled-Y action",
        ),
        ("qc.global_phase += 0.25\n" + CANONICAL, "Incorrect controlled-Y action"),
        ("return QuantumCircuit(qc.num_qubits + 1)", "Incorrect circuit width"),
        ("return QuantumCircuit(qc.num_qubits, 1)", "Classical bits"),
        (
            "from qiskit.circuit import Parameter\nqc.rx(Parameter('free'), 4)\nreturn qc",
            "Unbound parameters",
        ),
        ("qc.reset(4)\nreturn qc", "Circuit does not define a unitary operator"),
    ],
)
def test_checker_rejects_wrong_actions_and_interfaces(pinned, body, reason):
    pytest.importorskip("qiskit")
    with pytest.raises(AssertionError, match=reason):
        evaluate(pinned, body, graph=False)
