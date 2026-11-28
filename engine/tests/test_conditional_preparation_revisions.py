import os
from pathlib import Path

import pytest
from graph_control_support import run_graph_control

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.conditional_preparation_revisions import CORRECTION_RECIPE, PARITY_RECIPE
from graybench.datasets import load_suite
from graybench.evaluation_recipes import recipe_judge
from graybench.extraction import extract
from graybench.identity import canonical
from graybench.mixed_task_conditions import RecipeCondition, task_key
from graybench.providers import adapter

IMAGE = "sha256:" + "c" * 64
RECIPES = {121: CORRECTION_RECIPE, 128: PARITY_RECIPE}


@pytest.fixture(scope="module", params=["normal", "hard"])
def pinned(request):
    cache_text = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache_text:
        pytest.skip("Exact pinned task cache required")
    cache = Path(cache_text)
    return cache, load_suite(request.param, cache)


def test_revisions_bind_both_sources_and_freeze_mixed_campaign(pinned, model):
    cache, tasks = pinned
    sources = tasks[121], tasks[128]
    routes = {
        task_key(source): RecipeCondition(recipe=RECIPES[number])
        for number, source in zip(RECIPES, sources, strict=True)
    }
    setup = build_setup("conditional preparations", model, sources, IMAGE, task_conditions=routes)
    restored = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    routed = restored.tasks(cache)
    judge = restored.judge()
    for item, original in zip(routed, sources, strict=True):
        assert item.source == original
        assert item.public.prompt_format == original.public.prompt_format
        payload, manifest = judge.configuration(item)
        assert manifest["source_task_digest"] == original.digest
        assert manifest["release_eligible"] is False
        assert payload["graph_transport"]["mode"] == "delta-v1"
        own = recipe_judge(item.condition.recipe, image=IMAGE)
        assert own.revise(item.revised) == item.revised
        with pytest.raises(ValueError, match="exact pinned"):
            own.revise(original.model_copy(update={"canonical_solution": "changed"}))
        with pytest.raises(ValueError, match="exact pinned"):
            own.revise(item.revised.model_copy(update={"upstream_test": "def check(): pass"}))
        request = canonical(adapter(model.adapter).prepare(model, item.public, None).body)
        assert canonical(original.canonical_solution)[1:-1] not in request
        assert canonical(item.revised.upstream_test)[1:-1] not in request


def circuit_fixture(number, *, style="boolean", fault=None):
    from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
    from qiskit.circuit.classical import expr, types

    count = 1 if number == 121 else 3
    width, target = (1, 0) if number == 121 else (4, 3)
    qubits = QuantumRegister(width, "q")
    if number == 128 and style == "split":
        circuit = QuantumCircuit(qubits, ClassicalRegister(3, "m"), ClassicalRegister(1, "out"))
    else:
        name = "wrong" if fault == "register-name" else "c"
        circuit = QuantumCircuit(qubits, ClassicalRegister(count + 1, name))
    for bit in range(count):
        if fault != "missing-h":
            circuit.h(bit)
        if style == "split" and fault != "missing-measure":
            circuit.measure(bit, bit)
    if style != "split" and fault != "missing-measure":
        circuit.measure(range(count), range(count))
    if style == "split":
        circuit.barrier()

    def correction():
        if fault == "wrong-gate":
            circuit.z(target)
        elif fault == "wrong-wire":
            circuit.x(0)
        else:
            circuit.x(target)
            if fault == "double-x":
                circuit.x(target)

    bits = circuit.clbits
    if style == "permuted":
        positive, negative = QuantumCircuit(1, 3), QuantumCircuit(1, 3)
        with positive.if_test(expr.logic_not(expr.bit_xor(*positive.clbits[:2]))):
            positive.x(0)
        with negative.if_test(expr.bit_xor(*negative.clbits[:2])):
            negative.x(0)
        circuit.if_else((bits[1], 1), positive, negative, [target], [2, 0, 1])
    elif style == "guarded-index":
        value = expr.cast(bits[0], types.Uint(1))
        index = expr.cast(expr.logic_not(bits[0]), types.Uint(1))
        with circuit.if_test((bits[0], 1)):
            with circuit.if_test(expr.index(value, index)):
                correction()
    elif style == "enumerated":
        for value in range(1 << count):
            if value.bit_count() % 2:
                with circuit.if_test((circuit.cregs[0], value)):
                    correction()
    elif style == "nested":
        tail = expr.bit_xor(bits[1], bits[2])
        with circuit.if_test((bits[0], 1)) as otherwise:
            with circuit.if_test(expr.logic_not(tail)):
                correction()
        with otherwise:
            with circuit.if_test(tail):
                correction()
    else:
        if fault == "invalid-index":
            condition = expr.index(
                expr.cast(bits[0], types.Uint(1)),
                expr.cast(expr.logic_not(bits[0]), types.Uint(1)),
            )
        elif number == 121 and style == "cast":
            condition = expr.logic_and(expr.bit_and(circuit.cregs[0], 1), True)
        elif number == 121:
            condition = expr.lift(bits[1] if fault == "wrong-bit" else bits[0])
        elif style == "shift":
            register = circuit.cregs[0]
            condition = expr.bit_xor(
                expr.bit_xor(expr.index(register, 0), expr.index(expr.shift_right(register, 1), 0)),
                expr.index(expr.shift_right(register, 2), 0),
            )
        elif style == "indexed":
            register = circuit.cregs[0]
            condition = expr.bit_xor(
                expr.bit_xor(expr.index(register, 0), expr.index(register, 1)),
                expr.index(register, 2),
            )
        elif fault == "wrong-parity":
            condition = expr.bit_and(expr.bit_and(bits[0], bits[1]), bits[2])
        else:
            condition = expr.bit_xor(expr.bit_xor(bits[0], bits[1]), bits[2])
        if style == "else":
            with circuit.if_test(expr.logic_not(condition)) as otherwise:
                pass
            with otherwise:
                correction()
        elif style == "explicit":
            body = QuantumCircuit(1)
            body.x(0)
            circuit.if_test(condition, body, [target], [])
        else:
            with circuit.if_test(condition):
                if fault == "unconditional-reset":
                    circuit.id(target)
                else:
                    correction()
    if fault == "unconditional-reset":
        circuit.reset(target)
    elif fault == "unreachable-gate":
        with circuit.if_test((bits[count], 1)):
            circuit.reset(target)
    circuit.measure(target, 0 if fault == "wrong-final-bit" else count)
    return circuit


@pytest.mark.parametrize("number", [121, 128])
def test_pinned_reference_passes_current_graph(pinned, number):
    pytest.importorskip("qiskit")
    _, original = pinned
    source = original[number]
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(source)
    code = extract(source.canonical_solution, task.public, judge.inner.inner.extraction)
    assert code.error is None
    candidate = {}
    exec(compile(code.public_prefix + code.code, "<pinned-trusted-reference>", "exec"), candidate)
    calls = run_graph_control(task, judge, candidate[task.public.entry_point])
    assert calls == [((), {})]


@pytest.mark.parametrize(
    "number,style",
    [
        (121, "boolean"),
        (121, "else"),
        (121, "enumerated"),
        (121, "cast"),
        (121, "explicit"),
        (121, "guarded-index"),
        (128, "boolean"),
        (128, "else"),
        (128, "indexed"),
        (128, "split"),
        (128, "enumerated"),
        (128, "nested"),
        (128, "shift"),
        (128, "explicit"),
        (128, "permuted"),
    ],
)
def test_equivalent_branch_constructions_across_graph(pinned, number, style):
    pytest.importorskip("qiskit")
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    assert run_graph_control(
        judge.revise(tasks[number]), judge, lambda: circuit_fixture(number, style=style)
    ) == [((), {})]


@pytest.mark.parametrize(
    "number,fault,diagnostic",
    [
        (121, "missing-measure", "preparation and measurements"),
        (121, "unconditional-reset", "conditional corrections"),
        (121, "wrong-bit", "truth table"),
        (121, "invalid-index", "Classical index outside"),
        (121, "unreachable-gate", "conditional X"),
        (121, "double-x", "truth table"),
        (121, "wrong-final-bit", "final measurement"),
        (121, "register-name", "register named c"),
        (128, "missing-h", "Hadamard"),
        (128, "wrong-parity", "truth table"),
        (128, "double-x", "truth table"),
        (128, "wrong-wire", "correction target"),
        (128, "wrong-gate", "conditional X"),
    ],
)
def test_rejects_missing_preparation_and_incorrect_corrections(pinned, number, fault, diagnostic):
    pytest.importorskip("qiskit")
    _, tasks = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    with pytest.raises(AssertionError, match=diagnostic):
        run_graph_control(
            judge.revise(tasks[number]), judge, lambda: circuit_fixture(number, fault=fault)
        )
