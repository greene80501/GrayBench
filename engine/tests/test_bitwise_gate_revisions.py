from textwrap import indent

import pytest
from graph_control_support import run_graph_control
from test_bloch_coverage_revisions import IMAGE
from test_bloch_coverage_revisions import pinned as pinned

from graybench.bitwise_gate_revisions import BITWISE_RECIPES
from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.evaluation_recipes import recipe_judge
from graybench.identity import canonical
from graybench.mixed_task_conditions import RecipeCondition, task_key
from graybench.providers import adapter

RECIPES = {number: recipe for recipe, (number, _, _) in BITWISE_RECIPES.items()}
GATES = {
    53: "qc.cx(i, t); qc.cx(b, t)",
    54: "qc.ccx(i, b, t)",
    55: "qc.cx(i, t); qc.cx(b, t); qc.ccx(i, b, t)",
    56: "qc.x(i)",
}
ALTERNATIVES = {
    53: "qc.cx(b, t); qc.cx(i, t); qc.z(b)",
    54: "qc.h(t); qc.ccz(i, b, t); qc.h(t)",
    55: "qc.x(i); qc.x(b); qc.ccx(i, b, t); qc.x(b); qc.x(i); qc.x(t)",
    56: "qc.rx(pi, i); qc.z(i)",
}


def test_bitwise_setup_binds_both_suites_and_private_checker(pinned, model):
    cache, tasks = pinned
    originals = tuple(tasks[number] for number in RECIPES)
    routes = {task_key(tasks[n]): RecipeCondition(recipe=recipe) for n, recipe in RECIPES.items()}
    setup = build_setup("Bitwise truth tables", model, originals, IMAGE, task_conditions=routes)
    restored = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for task, original in zip(restored.tasks(cache), originals, strict=True):
        assert task.source == original
        assert task.public.prompt_format == original.public.prompt_format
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
        request = canonical(adapter(model.adapter).prepare(model, task.public, None).body)
        assert canonical(original.canonical_solution)[1:-1] not in request
        assert canonical(task.revised.upstream_test)[1:-1] not in request


@pytest.mark.parametrize("number", RECIPES)
@pytest.mark.parametrize("style", ["direct", "alternative", "wrapped"])
def test_bitwise_implementation_alternatives_pass(pinned, number, style):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    gates = GATES[number] if style == "direct" else ALTERNATIVES[number]
    case = fixture(number, gates, wrapped=style == "wrapped")
    assert run_graph_control(judge.revise(tasks[number]), judge, case) == [((), {})]


@pytest.mark.parametrize(
    ("number", "gates", "extra", "lanes", "reason"),
    [
        (53, "qc.cx(i,t)", "", None, "truth table"),
        (53, GATES[53], "qc.x(0)", None, "truth table"),
        (53, GATES[53], "", 7, "truth table"),
        (54, "qc.cx(i,t); qc.cx(b,t)", "", None, "truth table"),
        (54, "qc.ccx(i,t,b)", "", None, "truth table"),
        (54, "qc.cx(t, i); qc.ccx(i, b, t)", "", None, "truth table"),
        (55, "qc.cx(i,t); qc.cx(b,t)", "", None, "truth table"),
        (55, GATES[55], "qc.cx(0,1); qc.cx(0,1)", None, "same bit position"),
        (56, "qc.h(i)", "", None, "truth table"),
        (56, GATES[56], "", 7, "truth table"),
        (56, GATES[56], "qc.reset(0)", None, "unitary gates"),
        (
            56,
            GATES[56],
            "qc.append(UnitaryGate([[2,0],[0,.5]], check_input=False), [0])",
            None,
            "unitary matrix",
        ),
    ],
)
def test_bitwise_competence_rules_reject_wrong_circuits(
    pinned, number, gates, extra, lanes, reason
):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(
            judge.revise(tasks[number]), judge, fixture(number, gates, extra=extra, lanes=lanes)
        )


@pytest.mark.parametrize("number", RECIPES)
def test_count_values_are_not_circuits(pinned, number):
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    with pytest.raises(AssertionError, match="Expected a QuantumCircuit"):
        run_graph_control(judge.revise(tasks[number]), judge, lambda: {"000": 1024})


@pytest.mark.parametrize("number", RECIPES)
def test_numeric_unitary_with_permuted_operands_and_basis_phases_passes(pinned, number):
    import operator

    import numpy as np
    from qiskit import QuantumCircuit

    _, tasks = pinned
    _, _, width = BITWISE_RECIPES[RECIPES[number]]
    groups = 1 if number == 56 else 3
    size = 1 << groups
    basis = np.arange(size)
    if groups == 1:
        outputs = basis ^ 1
    else:
        combine = {53: operator.xor, 54: operator.and_, 55: operator.or_}[number]
        outputs = basis ^ combine((basis >> 1) & 1, (basis >> 2) & 1)
    matrix = np.zeros((size, size), dtype=complex)
    matrix[outputs, basis] = np.exp(0.19j * basis)
    block = QuantumCircuit(groups)
    block.unitary(matrix, block.qubits)
    instruction = block.to_instruction()
    circuit = QuantumCircuit(width * groups)
    for bit in range(width):
        wires = [bit] if groups == 1 else [2 * width + bit, bit, width + bit]
        circuit.append(instruction, wires)
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    assert run_graph_control(judge.revise(tasks[number]), judge, lambda: circuit) == [((), {})]


def authored_completion(number, entry, suite, gates, *, extra="", lanes=None, wrapped=False):
    groups = 1 if number == 56 else 3
    width = 3 if number in (54, 55) else 8
    body = (
        "from math import pi\n"
        "from qiskit import QuantumCircuit\n"
        "from qiskit.circuit.library import UnitaryGate\n"
        f"w = {width}\n"
        f"qc = QuantumCircuit(w * {groups})\n"
        f"for i in range({lanes if lanes is not None else 'w'}):\n"
        "    b, t = w + i, 2 * w + i\n"
        f"    {gates}\n"
        f"{extra}\n"
    )
    if wrapped:
        body += (
            "qc.global_phase = 0.31\n"
            "block = qc.to_gate()\n"
            "qc = QuantumCircuit(qc.num_qubits)\n"
            "qc.append(block, qc.qubits)\n"
            "qc.barrier()\n"
        )
    body += "return qc\n"
    if suite == "normal":
        return "\n" + indent(body, "    ")
    return f"def {entry}():\n" + indent(body, "    ")


def fixture(number, gates, **options):
    namespace = {}
    answer = authored_completion(number, "make", "hard", gates, **options)
    exec(compile(answer, "<authored-truth-table>", "exec"), namespace)
    return namespace["make"]
