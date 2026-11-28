import os
from pathlib import Path

import pytest
from graph_control_support import run_graph_control

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.datasets import load_suite
from graybench.evaluation_recipes import recipe_judge
from graybench.graph_limits import DENSE_GRAPH_OUTPUT_BYTES, DENSE_GRAPH_PROFILE
from graybench.identity import canonical
from graybench.mixed_task_conditions import RecipeCondition, task_key
from graybench.providers import adapter
from graybench.task110_revision import TRACK

IMAGE = "sha256:" + "b" * 64


@pytest.fixture(scope="module", params=["normal", "hard"])
def source(request):
    location = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not location:
        pytest.skip("Exact pinned task cache required")
    cache = Path(location)
    return cache, load_suite(request.param, cache)


def test_source_pins_standalone_and_mixed_campaigns(source, model):
    cache, tasks = source
    original = tasks[110]
    judge = recipe_judge(TRACK, image=IMAGE)
    revised = judge.revise(original)
    assert judge.revise(revised) == revised
    assert revised.public.prompt_format == original.public.prompt_format
    assert revised.public.family_id == original.public.family_id
    for task in (original, revised):
        for change in ({"canonical_solution": "tampered"}, {"upstream_test": "def check(): pass"}):
            with pytest.raises(ValueError, match="exact pinned"):
                judge.revise(task.model_copy(update=change))
    setup = build_setup("clifford list", model, (original,), IMAGE, evaluation_recipe=TRACK)
    assert setup.tasks(cache) == (revised,)
    mixed = build_setup(
        "clifford with loop",
        model,
        (original, tasks[150]),
        IMAGE,
        task_conditions={
            task_key(original): RecipeCondition(recipe=TRACK),
            task_key(tasks[150]): RecipeCondition(recipe="qhe150-conditional-loop-graph-v1"),
        },
    )
    frozen = CampaignSetup.model_validate_json(canonical(mixed.model_dump(mode="json")))
    task, loop = frozen.tasks(cache)
    assert task.revised == revised
    assert loop.condition.recipe == "qhe150-conditional-loop-graph-v1"
    payload, manifest = frozen.judge().configuration(task)
    assert payload["graph_transport"]["mode"] == "delta-v1"
    assert payload["graph_transport"]["resource_profile"] == DENSE_GRAPH_PROFILE
    assert payload["graph_transport"]["state_bytes"] == DENSE_GRAPH_OUTPUT_BYTES
    assert setup.output_limit == frozen.output_limit == DENSE_GRAPH_OUTPUT_BYTES
    assert manifest["source_task_digest"] == original.digest
    assert manifest["release_eligible"] is False
    request = canonical(adapter(model.adapter).prepare(model, task.public, None).body)
    assert canonical(task.public.prompt)[1:-1] in request
    assert canonical(original.canonical_solution)[1:-1] not in request
    assert canonical(revised.upstream_test)[1:-1] not in request


def correct_circuits(circuit, n, *, style="copies"):
    import numpy as np
    from qiskit import QuantumCircuit, transpile
    from qiskit.circuit.library import UnitaryGate
    from qiskit.quantum_info import Operator

    if style == "alias":
        return [circuit] * n
    if style == "in-place-pair":
        circuit.t(0)
        circuit.tdg(0)
        return [circuit] * n
    if style == "layout":
        output = circuit.copy()
        output._layout = transpile(
            circuit, initial_layout=list(reversed(range(circuit.num_qubits)))
        ).layout
        return [output] * n
    if style == "unitary":
        matrix = Operator.from_circuit(circuit, ignore_set_layout=True).data
        output = QuantumCircuit(circuit.num_qubits)
        output.append(UnitaryGate(matrix), range(circuit.num_qubits))
        return [output] * n
    result = []
    for _ in range(n):
        item = circuit.copy()
        if style == "phase":
            item.global_phase += 0.83
        elif style == "non-clifford-gate-pair":
            item.t(0)
            item.tdg(0)
        elif style == "dense":
            for _ in range(4):
                item.append(
                    UnitaryGate(np.eye(1 << circuit.num_qubits, dtype=complex)),
                    range(circuit.num_qubits),
                )
        result.append(item)
    return result


def incorrect_circuits(circuit, n, *, fault):
    from qiskit import QuantumCircuit, QuantumRegister

    if fault == "empty":
        return []
    if fault == "tuple":
        return tuple(circuit.copy() for _ in range(n))
    if fault == "short":
        return [circuit] * max(0, n - 1)
    if fault == "non-circuit":
        return [None] * n
    if fault == "modified-width":
        circuit.add_register(QuantumRegister(1, "added"))
        return [circuit] * n
    if fault == "modified-action":
        circuit.x(0)
        return [circuit] * n
    result = [circuit.copy() for _ in range(n)]
    if not result:
        return result
    if fault == "nonunitary":
        result[-1].reset(0)
    elif fault == "non-clifford":
        result[-1].t(0)
    elif fault == "wrong-late-output" and n > 1:
        result[-1].z(0)
    elif fault == "classical-bit":
        result[-1] = QuantumCircuit(circuit.num_qubits, 1)
    return result


@pytest.mark.parametrize(
    "style",
    [
        "copies",
        "alias",
        "phase",
        "non-clifford-gate-pair",
        "unitary",
        "in-place-pair",
        "layout",
        "dense",
    ],
)
def test_equivalent_circuit_representations_cross_the_graph(source, style):
    pytest.importorskip("qiskit")
    _, tasks = source
    judge = recipe_judge(TRACK, image=IMAGE)
    task = judge.revise(tasks[110])
    calls = run_graph_control(
        task, judge, lambda circuit, n: correct_circuits(circuit, n, style=style)
    )
    counts = [args[1] for args, _ in calls]
    assert set(counts) == set(range(11))
    assert counts.count(10) == 2


@pytest.mark.parametrize(
    "fault,diagnostic",
    [
        ("empty", "number of circuits"),
        ("tuple", "Python list"),
        ("short", "number of circuits"),
        ("non-circuit", "QuantumCircuit"),
        ("modified-width", "quantum or classical width"),
        ("modified-action", "Clifford action"),
        ("nonunitary", "numeric operator"),
        ("non-clifford", "Clifford action"),
        ("wrong-late-output", "Clifford action"),
        ("classical-bit", "quantum or classical width"),
    ],
)
def test_incorrect_lists_and_post_call_input_changes_fail(source, fault, diagnostic):
    pytest.importorskip("qiskit")
    _, tasks = source
    judge = recipe_judge(TRACK, image=IMAGE)
    task = judge.revise(tasks[110])
    with pytest.raises(AssertionError, match=diagnostic):
        run_graph_control(
            task, judge, lambda circuit, n: incorrect_circuits(circuit, n, fault=fault)
        )
