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
    45: "qhe45-seeded-clifford-tableau-graph-v1",
    46: "qhe46-seeded-linear-map-graph-v1",
    93: "qhe93-seeded-clifford-action-graph-v1",
    127: "qhe127-measured-seeded-circuit-graph-v1",
}
SIGNATURES = {45: "n_qubits, seed", 46: "n_qubits, seed", 93: "n_qubits", 127: "seed=17"}
IMPORTS = """import numpy as np
from qiskit import ClassicalRegister, QuantumCircuit
from qiskit.circuit.library import GraphState, LinearFunction
from qiskit.circuit.random import random_circuit
from qiskit.quantum_info import Clifford, random_clifford
from qiskit.synthesis import synth_clifford_full
from qiskit.synthesis.linear import random_invertible_binary_matrix
"""
ALTERNATIVES = {
    45: "return Clifford(random_clifford(n_qubits, seed=seed).tableau.copy())",
    46: """matrix = random_invertible_binary_matrix(n_qubits, seed=seed)
original = LinearFunction(matrix).definition
return LinearFunction(original)""",
    93: """circuit = random_clifford(n_qubits, seed=1234).to_circuit()
wrapped = GraphState(np.zeros((n_qubits, n_qubits), dtype=int))
wrapped.clear()
wrapped.global_phase = 0.13
wrapped.append(circuit.to_gate(), range(n_qubits))
return wrapped""",
    127: """circuit = random_circuit(4, 3, seed=seed)
instructions = list(circuit.data)
for index, (left, right) in enumerate(zip(instructions, instructions[1:])):
    if set(left.qubits).isdisjoint(right.qubits):
        instructions[index:index + 2] = [right, left]
        circuit.data = instructions
        break
circuit.add_register(ClassicalRegister(4, 'answers'))
circuit.barrier()
circuit.measure([3, 2, 1, 0], [3, 2, 1, 0])
return circuit""",
}
WRONG = [
    (45, "return Clifford(QuantumCircuit(n_qubits))", "tableau"),
    (45, "return random_clifford(n_qubits, seed=17)", "tableau"),
    (46, "return LinearFunction(np.eye(n_qubits, dtype=bool))", "binary map"),
    (
        46,
        """gate = LinearFunction(random_invertible_binary_matrix(n_qubits, seed=seed))
gate.definition = QuantumCircuit(n_qubits)
return gate""",
        "implemented linear map",
    ),
    (93, "return synth_clifford_full(random_clifford(6, seed=1234))", "width"),
    (
        93,
        """circuit = synth_clifford_full(random_clifford(n_qubits, seed=1234))
circuit.z(0)
return circuit""",
        "Clifford action",
    ),
    (127, "return random_circuit(4, 3, measure=True, seed=17)", "seeded gate sequence"),
    (
        127,
        """circuit = random_circuit(4, 3, measure=True, seed=seed)
circuit.data.pop()
circuit.measure(3, 2)
return circuit""",
        "measurements",
    ),
]


def function(code, entry):
    namespace = {}
    exec(compile(code, "<authored-circuit-generation>", "exec"), namespace)
    return namespace[entry]


def authored(number, body):
    return function(
        IMPORTS + f"def authored({SIGNATURES[number]}):\n" + indent(body + "\n", "    "),
        "authored",
    )


def test_circuit_generation_routes_freeze_both_pinned_ancestries(pinned, model):
    cache, records = pinned
    sources = tuple(records[number] for number in RECIPES)
    conditions = Path(__file__).resolve().parents[1] / "examples"
    conditions /= "qhe-protected-development-conditions.json"
    rows = json.loads(conditions.read_text(encoding="utf-8"))
    setup = build_setup(
        "Circuit generation",
        model,
        sources,
        IMAGE,
        extraction="unique_entrypoint_fence_v4",
        task_conditions={
            task_key(source): RecipeCondition.model_validate(rows[task_key(source)])
            for source in sources
        },
    )
    restored = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for source, number, task in zip(sources, RECIPES, restored.tasks(cache), strict=True):
        payload, manifest = restored.judge().configuration(task)
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert task.source == source and not manifest["release_eligible"]
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in task.public.prompt
        assert task.public.prompt_format == source.public.prompt_format
        judge = recipe_judge(RECIPES[number], image=IMAGE)
        assert judge.revise(task.revised) == task.revised
        request = canonical(adapter(model.adapter).prepare(model, task.public, None).body)
        assert canonical(task.revised.upstream_test)[1:-1] not in request
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"canonical_solution": "different"}))
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(task.revised.model_copy(update={"upstream_test": "different"}))


@pytest.mark.parametrize("number", RECIPES)
def test_generation_reference_and_alternative(pinned, number):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(records[number])
    extracted = extract(task.canonical_solution, task.public, "unique_entrypoint_fence_v4")
    assert not extracted.error
    reference = function(extracted.public_prefix + extracted.code, task.public.entry_point)
    for candidate in (reference, authored(number, ALTERNATIVES[number])):
        calls = run_graph_control(task, judge, candidate)
        assert len(calls) >= 5
        if number in (45, 46):
            assert len({args[0] for args, _ in calls if args}) > 2
            assert len({args[1] for args, _ in calls if args}) > 2
            assert any(kwargs.keys() == {"n_qubits", "seed"} for _, kwargs in calls)
        if number == 93:
            assert any(kwargs.keys() == {"n_qubits"} for _, kwargs in calls)
        if number == 127:
            assert ((), {}) in calls
            assert any(kwargs.keys() == {"seed"} for _, kwargs in calls)
            assert len(calls) == len({(args, tuple(kwargs.items())) for args, kwargs in calls})


@pytest.mark.parametrize(("number", "body", "reason"), WRONG)
def test_generation_rejects_wrong_behavior(pinned, number, body, reason):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(judge.revise(records[number]), judge, authored(number, body))
