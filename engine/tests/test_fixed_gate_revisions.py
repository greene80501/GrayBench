from textwrap import indent

import pytest
from graph_control_support import run_graph_control
from test_bloch_coverage_revisions import IMAGE
from test_bloch_coverage_revisions import pinned as pinned

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.circuit_wire import WireError
from graybench.evaluation_recipes import recipe_judge
from graybench.extraction import extract
from graybench.fixed_gate_revisions import FIXED_GATE_RECIPES
from graybench.graph_instruction import validate_pauli_parameters
from graybench.identity import canonical
from graybench.mixed_task_conditions import RecipeCondition, task_key
from graybench.providers import adapter

RECIPES = {number: recipe for recipe, (number, _) in FIXED_GATE_RECIPES.items()}
MATRIX = "[[0,0,0,1],[0,0,1,0],[1,0,0,0],[0,1,0,0]]"

CORRECT = {
    4: (
        f"qc.append(UnitaryGate({MATRIX}), [0, 1])",
        f"qc.unitary(SwapGate().to_matrix() @ np.array({MATRIX}) @ SwapGate().to_matrix(), [1, 0])",
    ),
    57: (
        "qc.cx(1,0); qc.cx(0,1); qc.cx(1,0)",
        "qc.cx(0,1); qc.cx(1,0); qc.cx(0,1); qc.append(GlobalPhaseGate(0.28), [])",
    ),
    58: ("qc.ry(pi/4,1); qc.cx(0,1); qc.ry(-pi/4,1)",),
    59: ("qc.h(0); qc.cx(1,0); qc.h(0)",),
    60: (
        "qc.p(-pi/2,1); qc.cx(0,1); qc.p(pi/2,1)",
        "qc.unitary(np.diag([1,-1j]),[1]); qc.cx(0,1); qc.unitary(np.diag([1,1j]),[1])",
        "qc.pauli('Z',[0]); qc.sdg(1); qc.cx(0,1); qc.s(1); qc.pauli('Z',[0])",
    ),
}
WRONG = [
    (4, "qc.cx(1,0); qc.x(1)", "gate basis"),
    (4, f"qc.unitary(np.array({MATRIX}).T, [0,1])", "complete two-qubit action"),
    (4, f"qc.unitary({MATRIX}, [0,1]); qc.unitary(np.eye(4), [0,1])", "exactly one"),
    (57, "qc.swap(0,1)", "gate basis"),
    (57, "qc.cx(0,1); qc.cx(1,0)", "complete two-qubit action"),
    (58, "qc.ry(pi/4,0); qc.cx(1,0); qc.ry(-pi/4,0)", "complete two-qubit action"),
    (58, "qc.ry(pi/4,1); qc.cx(0,1); qc.ry(pi/4,1)", "complete two-qubit action"),
    (59, "qc.h(1); qc.cx(0,1); qc.h(0)", "complete two-qubit action"),
    (59, "qc.cz(0,1)", "gate basis"),
    (60, "qc.sdg(1); qc.cx(0,1); qc.s(1); qc.cx(1,0); qc.cx(1,0)", "exactly one"),
    (60, "qc.s(1); qc.cx(0,1); qc.sdg(1)", "complete two-qubit action"),
    (60, "qc.cx(0,1)", "complete two-qubit action"),
    (60, "qc.sdg(1); qc.cx(0,1); qc.s(1); qc.reset(1)", "gate basis"),
    (
        60,
        "qc.cx(0,1); qc.append(UnitaryGate([[2,0],[0,0.5]], check_input=False), [0])",
        "unitary matrix",
    ),
]


def test_family_is_frozen_before_generation(pinned, model):
    cache, tasks = pinned
    originals = tuple(tasks[number] for number in RECIPES)
    routes = {
        task_key(tasks[number]): RecipeCondition(recipe=recipe)
        for number, recipe in RECIPES.items()
    }
    setup = build_setup("Fixed gates", model, originals, IMAGE, task_conditions=routes)
    restored = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for task, original in zip(restored.tasks(cache), originals, strict=True):
        assert task.source == original
        payload, manifest = restored.judge().configuration(task)
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert manifest["release_eligible"] is False
        assert manifest["source_task_digest"] == original.digest
        judge = recipe_judge(task.condition.recipe, image=IMAGE)
        assert judge.revise(task.revised) == task.revised
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(original.model_copy(update={"canonical_solution": "changed"}))
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(task.revised.model_copy(update={"upstream_test": "def check(): pass"}))
        body = canonical(adapter(model.adapter).prepare(model, task.public, None).body)
        assert canonical(original.canonical_solution)[1:-1] not in body
        assert canonical(task.revised.upstream_test)[1:-1] not in body


@pytest.mark.parametrize("number", RECIPES)
def test_reference_passes_in_both_suites(pinned, number):
    _, tasks = pinned
    source = tasks[number]
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(source)
    completion = extract(source.canonical_solution, task.public, judge.inner.inner.extraction)
    assert not completion.error
    namespace = {}
    exec(
        compile(completion.public_prefix + completion.code, "<pinned-reference>", "exec"), namespace
    )
    assert run_graph_control(task, judge, namespace[source.public.entry_point]) == [((), {})]


@pytest.mark.parametrize(
    ("number", "gates"),
    [(number, gates) for number, versions in CORRECT.items() for gates in versions],
)
def test_alternatives_preserve_basis_and_full_action(pinned, number, gates):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    candidate = fixture(gates, composite=True, phase=0.37)
    assert run_graph_control(judge.revise(tasks[number]), judge, candidate) == [((), {})]


@pytest.mark.parametrize("number", (57, 58, 59))
def test_original_prompt_allows_redundant_pairs(pinned, number):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    candidate = fixture("qc.cx(0,1); qc.cx(0,1); " + CORRECT[number][0])
    assert run_graph_control(judge.revise(tasks[number]), judge, candidate) == [((), {})]


@pytest.mark.parametrize(("number", "gates", "reason"), WRONG)
def test_wrong_basis_action_or_cx_count_fails(pinned, number, gates, reason):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(judge.revise(tasks[number]), judge, fixture(gates))


def test_nested_cx_count_and_wire_order_apply_to_primitive_operations(pinned):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[60], image=IMAGE)
    task = judge.revise(tasks[60])
    good = CORRECT[60][0]
    extra = fixture("qc.cx(1,0); qc.cx(1,0); " + good, composite=True)
    with pytest.raises(AssertionError, match="exactly one expanded CX"):
        run_graph_control(task, judge, extra)
    reverse_wrapper = "\nwrapped = qc.to_gate()\nqc = QuantumCircuit(2)\nqc.append(wrapped,[1,0])"
    wrong = fixture(good + reverse_wrapper)
    with pytest.raises(AssertionError, match="complete two-qubit action"):
        run_graph_control(task, judge, wrong)
    reversed_body = "qc.p(-pi/2,0); qc.cx(1,0); qc.p(pi/2,0)"
    assert run_graph_control(task, judge, fixture(reversed_body + reverse_wrapper)) == [((), {})]


@pytest.mark.parametrize(("label", "width"), [("A", 1), ("X", 2)])
def test_pauli_label_must_match_the_gate_width_and_alphabet(label, width):
    with pytest.raises(WireError, match="one IXYZ label"):
        validate_pauli_parameters([label], width, 0)


def fixture(gates, **options):
    namespace = {}
    completion = authored_completion(gates, "make", "hard", **options)
    exec(compile(completion, "<authored-fixed-gate>", "exec"), namespace)
    return namespace["make"]


def authored_completion(gates, entry, suite, *, composite=False, phase=0):
    imports = (
        "from math import pi\n"
        "import numpy as np\n"
        "from qiskit import QuantumCircuit\n"
        "from qiskit.circuit.library import GlobalPhaseGate, SwapGate, UnitaryGate\n"
    )
    body = f"qc = QuantumCircuit(2)\n{gates}\nqc.global_phase = {phase!r}\n"
    if composite:
        body += (
            "middle = QuantumCircuit(2)\n"
            "middle.append(qc.to_gate(), [1,0])\n"
            "middle.barrier()\n"
            "qc = QuantumCircuit(2)\n"
            "qc.append(middle.to_instruction(), [1,0])\n"
        )
    body += "return qc\n"
    if suite == "normal":
        return "\n" + indent(imports + body, "    ")
    return imports + f"def {entry}():\n" + indent(body, "    ")
