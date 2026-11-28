import json
import os
from pathlib import Path

import pytest

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.datasets import load_suite
from graybench.evaluation_recipes import recipe_judge
from graybench.graph_anchors import PublicAnchorRegistry
from graybench.graph_delta import DeltaGraphArena
from graybench.graph_limits import GraphLimits
from graybench.graph_rpc import validate_root_shapes
from graybench.graph_wire import GraphArena
from graybench.identity import canonical
from graybench.mixed_task_conditions import RecipeCondition
from graybench.providers import adapter
from graybench.task150_revision import OUTPUT_BYTES, TRACK

IMAGE = "sha256:" + "a" * 64


@pytest.fixture(scope="module", params=["normal", "hard"])
def pinned(request):
    cache = os.getenv("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Exact pinned cache required")
    return load_suite(request.param, Path(cache))[150]


def test_recipe_reconstructs_from_both_pins_in_a_mixed_plan(model, pinned):
    judge = recipe_judge(TRACK, image=IMAGE)
    revised = judge.revise(pinned)
    assert judge.revise(revised) == revised
    assert revised.public.prompt_format == pinned.public.prompt_format
    for task in (revised, pinned):
        for update in (
            {"upstream_test": "def check(candidate): pass"},
            {"canonical_solution": "tampered"},
        ):
            with pytest.raises(ValueError, match="exact pinned"):
                judge.revise(task.model_copy(update=update))
    key = f"{pinned.public.suite}/{pinned.public.task_id}"
    cache = Path(os.environ["GRAYBENCH_TEST_CACHE"])
    neighbor = load_suite(pinned.public.suite, cache)[149]
    neighbor_key = f"{neighbor.public.suite}/{neighbor.public.task_id}"
    standalone = build_setup("loop recipe", model, (pinned,), IMAGE, evaluation_recipe=TRACK)
    assert standalone.tasks(cache) == (revised,)
    setup = build_setup(
        "mixed loop recipe",
        model,
        (neighbor, pinned),
        IMAGE,
        task_conditions={
            key: RecipeCondition(recipe=TRACK),
            neighbor_key: RecipeCondition(recipe="qhe149-most-common-bitstring-v1"),
        },
    )
    restored = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    adjacent, task = restored.tasks(cache)
    assert adjacent.condition.recipe == "qhe149-most-common-bitstring-v1"
    assert task.revised == revised
    payload, manifest = restored.judge().configuration(task)
    assert payload["graph_transport"]["mode"] == "delta-v1"
    assert payload["graph_transport"]["state_bytes"] == OUTPUT_BYTES
    assert manifest["source_task_digest"] == pinned.digest
    assert manifest["release_eligible"] is False
    request = canonical(adapter(model.adapter).prepare(model, revised.public, None).body)
    assert canonical(revised.public.prompt)[1:-1] in request
    assert canonical(pinned.canonical_solution)[1:-1] not in request
    assert canonical(revised.upstream_test)[1:-1] not in request


def builder_loop(qc, n, *, fault=None, predicate="bit"):
    from math import pi

    from qiskit.circuit.classical import expr
    from qiskit.circuit.library import CXGate

    if fault == "prefix":
        qc.data.clear()
    if fault == "phase":
        qc.global_phase = qc.global_phase + 0.4
    if predicate == "phase-wrap":
        qc.global_phase = qc.global_phase - 5e-12
    if fault == "prefix-control":
        for index, operation in enumerate(qc.data):
            if operation.name == "cx":
                qc.data[index] = operation.replace(operation=CXGate(ctrl_state=0))
                break
    iterations = 2 if fault == "fixed" else n
    with qc.for_loop(range(iterations)) as index:
        qc.ry(0 if n == 1 else ((-pi if fault == "angle" else pi) * index) / n, 0)
        qc.h(0)
        if fault == "reverse":
            qc.cx(1, 0)
        else:
            qc.cx(0, 1, ctrl_state=0 if fault == "open-control" else None)
        qc.measure(0, 1 if fault == "measurement" and qc.num_clbits > 1 else 0)
        if predicate == "expression":
            condition = expr.logic_not(expr.not_equal(qc.clbits[0], True))
        elif predicate == "cast":
            target = qc.cregs[0] if len(qc.cregs[0]) == 1 else qc.clbits[0]
            condition = expr.logic_and(target, True)
        elif predicate == "register" and len(qc.cregs[0]) == 1:
            condition = (qc.cregs[0], 1)
        else:
            bit = 1 if fault == "condition" and qc.num_clbits > 1 else 0
            condition = (qc.clbits[bit], 0 if fault == "inverted" else 1)
        with qc.if_test(condition):
            if fault == "no-break":
                qc.cx(0, 1)
            else:
                qc.break_loop()
        if fault == "extra":
            qc.h(0)
    return qc


def explicit_loop(qc, n, *, partial_break=False):
    from math import pi

    from qiskit import QuantumCircuit
    from qiskit.circuit import BreakLoopOp, Parameter

    parameter = Parameter("iteration")
    extra_scope = qc.num_qubits > 2 and qc.num_clbits > 1
    qubits = [1, 0, 2] if extra_scope else [1, 0]
    clbits = [0, 1] if extra_scope else [0]
    body = QuantumCircuit(len(qubits), len(clbits))
    branch_qubits, branch_clbits = (qubits[:2], clbits[:1]) if partial_break else (qubits, clbits)
    branch_width = len(branch_qubits), len(branch_clbits)
    keep_going, stop = QuantumCircuit(*branch_width), QuantumCircuit(*branch_width)
    body.ry(parameter * pi / n, 1)
    body.h(1)
    body.cx(1, 0)
    body.measure(1, 0)
    stop.append(BreakLoopOp(*branch_width), range(branch_width[0]), range(branch_width[1]))
    body.if_else((body.clbits[0], False), keep_going, stop, branch_qubits, branch_clbits)
    result = qc.copy()
    result.for_loop(list(range(n)), parameter, body, qubits, clbits)
    return result


def evaluate(pinned, candidate, *, graph):
    judge = recipe_judge(TRACK, image=IMAGE)
    task = judge.revise(pinned)
    trusted = {}
    exec(compile(task.upstream_test, "<trusted-loop-check>", "exec"), trusted)
    if not graph:
        trusted["check"](candidate)
        return []

    payload, _ = judge.configuration(task)
    limits = GraphLimits.from_record(payload["graph_limits"])
    anchors = PublicAnchorRegistry.capture()
    oracle, worker = (
        DeltaGraphArena(
            GraphArena(side=side, session="task150-control", limits=limits, anchors=anchors),
            wire_limit=limits.message_bytes,
        )
        for side in ("judge", "candidate")
    )
    counts = []

    def invoke(qc, n):
        counts.append(n)
        sequence = len(counts)
        record = oracle.snapshot({"args": (qc, n), "kwargs": {}}, sequence=sequence)
        request = worker.prepare(json.loads(canonical(record)), sequence=sequence)
        validate_root_shapes(request.snapshot)
        arguments = worker.commit(request)
        result = candidate(*arguments["args"])
        record = worker.snapshot(
            {**arguments, "result": result, "exception_args": None}, sequence=sequence
        )
        response = oracle.prepare(json.loads(canonical(record)), sequence=sequence)
        validate_root_shapes(response.snapshot, response=True, raised=None)
        return oracle.commit(response)["result"]

    trusted["check"](invoke)
    return counts


@pytest.mark.parametrize(
    "style", ["bit", "register", "expression", "cast", "explicit", "phase-wrap"]
)
def test_equivalent_loop_constructions_across_the_graph(pinned, style):
    pytest.importorskip("qiskit")
    candidate = (
        explicit_loop if style == "explicit" else lambda qc, n: builder_loop(qc, n, predicate=style)
    )
    counts = evaluate(pinned, candidate, graph=True)
    assert set(counts) == set(range(1, 9))
    assert len(counts) > len(set(counts))


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("fixed", "iteration"),
        ("no-break", "break"),
        ("inverted", "break"),
        ("angle", "rotation"),
        ("measurement", "operands"),
        ("condition", "measured bit"),
        ("reverse", "operands"),
        ("open-control", "operands"),
        ("prefix", "prefix"),
        ("prefix-control", "prefix"),
        ("phase", "phase"),
        ("extra", "loop body"),
    ],
)
def test_invalid_dynamic_circuits_are_rejected(pinned, fault, reason):
    pytest.importorskip("qiskit")
    with pytest.raises(AssertionError, match=reason):
        evaluate(
            pinned,
            lambda qc, n: builder_loop(qc, n, fault=fault),
            graph=fault in ("fixed", "inverted", "no-break", "prefix", "condition", "open-control"),
        )


def test_break_must_cover_extra_enclosing_loop_resources(pinned):
    pytest.importorskip("qiskit")
    with pytest.raises(AssertionError, match="whole loop"):
        evaluate(pinned, lambda qc, n: explicit_loop(qc, n, partial_break=True), graph=True)
