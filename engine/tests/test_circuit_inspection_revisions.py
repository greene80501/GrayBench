from textwrap import indent

import pytest
from graph_control_support import run_graph_control
from test_bloch_coverage_revisions import IMAGE
from test_bloch_coverage_revisions import pinned as pinned

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.evaluation_recipes import recipe_judge
from graybench.identity import canonical
from graybench.mixed_task_conditions import RecipeCondition, task_key
from graybench.providers import adapter

RECIPES = {
    74: "qhe74-split-barriers-graph-v1",
    79: "qhe79-count-instructions-graph-v1",
    80: "qhe80-count-gates-graph-v1",
    95: "qhe95-remove-barriers-graph-v1",
    99: "qhe99-remove-unbound-gates-graph-v1",
}
IMPORTS = """from qiskit import QuantumCircuit
from qiskit.circuit import Barrier, Gate, Parameter
from qiskit.transpiler.passes import RemoveBarriers
"""
STRIP_BARRIERS = """from qiskit.circuit import ControlFlowOp

def strip(source):
    result = source.copy_empty_like()
    for item in source.data:
        operation = item.operation
        if isinstance(operation, Barrier):
            continue
        if isinstance(operation, ControlFlowOp):
            operation = operation.replace_blocks(tuple(strip(block) for block in operation.blocks))
        result.append(operation, item.qubits, item.clbits)
    return result

"""
REORDER_DISJOINT = (
    STRIP_BARRIERS
    + """result = strip(circuit)
if len(result.data) >= 2:
    first, second = result.data[:2]
    if first.operation.name == 'h' and second.operation.name == 's':
        if set(first.qubits).isdisjoint(second.qubits):
            changed = result.copy_empty_like()
            for item in (second, first, *result.data[2:]):
                changed.append(item)
            return changed
return result"""
)
CORRECT = {
    74: """parts = [circuit.copy_empty_like()]
for item in circuit.data:
    if isinstance(item.operation, Barrier):
        parts.append(circuit.copy_empty_like())
    else:
        parts[-1].append(item)
return parts""",
    79: "return len(circuit.data)",
    80: "return sum(isinstance(item.operation, Gate) for item in circuit.data)",
    95: STRIP_BARRIERS + "return strip(circuit)",
    99: """output = circuit.copy_empty_like()
for item in circuit.data:
    gate = item.operation
    if not (isinstance(gate, Gate) and gate.is_parameterized()):
        output.append(item)
return output""",
}
WRONG = {
    74: """segments = []
for count in (1, 4, 0, 1):
    result = QuantumCircuit(3)
    for _ in range(count):
        result.h(0)
    segments.append(result)
return segments""",
    79: "return min(8, max(1, len(circuit.data)))",
    80: "return sum(item.operation.name in ('cx', 'tdg') for item in circuit.data)",
    95: """result = QuantumCircuit(1)
result.h(0)
result.x(0)
return result""",
    99: """result = QuantumCircuit(2)
result.rx(0.1, 1)
result.rz(0.4, 0)
return result""",
}
TOP_LEVEL_ONLY = """result = circuit.copy_empty_like()
for item in circuit.data:
    if not isinstance(item.operation, Barrier):
        result.append(item)
return result"""
FIRST_PARAM_ONLY = CORRECT[99].replace(
    "isinstance(gate, Gate) and gate.is_parameterized()",
    "gate.params and isinstance(gate.params[0], Parameter)",
)
DROP_NONGATE_PARAMS = CORRECT[99].replace("isinstance(gate, Gate) and ", "")
CHANGED_DEFINITION = (
    STRIP_BARRIERS
    + """from qiskit.circuit.library import XGate

source = strip(circuit)
result = source.copy_empty_like()
replacement = XGate().to_mutable()
replacement.definition = QuantumCircuit(1)
replacement.definition.z(0)
for item in source.data:
    if item.operation.base_class is XGate:
        item = item.replace(operation=replacement)
    result.append(item)
return result"""
)
CHANGED_BASE_GATE = (
    STRIP_BARRIERS
    + """from qiskit.circuit.library import CXGate, ZGate

source = strip(circuit)
result = source.copy_empty_like()
replacement = CXGate().to_mutable()
replacement.base_gate = ZGate()
for item in source.data:
    if item.operation.base_class is CXGate:
        item = item.replace(operation=replacement)
    result.append(item)
return result"""
)
RECURSIVE_UNBOUND = """from qiskit.circuit import ControlFlowOp

def strip(source):
    result = source.copy_empty_like()
    for item in source.data:
        op = item.operation
        if isinstance(op, Gate) and op.is_parameterized():
            continue
        if isinstance(op, ControlFlowOp):
            op = op.replace_blocks(tuple(strip(block) for block in op.blocks))
        result.append(op, item.qubits, item.clbits)
    return result

return strip(circuit)"""
MOVE_READ_BEFORE_WRITE = (
    STRIP_BARRIERS
    + """from qiskit.circuit import IfElseOp, Measure

result = strip(circuit)
items = list(result.data)
for index, instruction in enumerate(items):
    if isinstance(instruction.operation, IfElseOp) and not instruction.clbits:
        bit = instruction.operation.condition[0]
        for position, previous in enumerate(items[:index]):
            if isinstance(previous.operation, Measure) and previous.clbits == (bit,):
                items.insert(position, items.pop(index))
                changed = result.copy_empty_like()
                for item in items:
                    changed.append(item)
                return changed
return result"""
)


def test_inspection_routes_bind_request_and_frozen_source(pinned, model):
    cache, pinned_tasks = pinned
    sources = tuple(pinned_tasks[number] for number in RECIPES)
    routes = {
        task_key(source): RecipeCondition(recipe=recipe)
        for source, recipe in zip(sources, RECIPES.values(), strict=True)
    }
    setup = build_setup(
        "Circuit inspection conditions",
        model,
        sources,
        IMAGE,
        extraction="unique_entrypoint_fence_v4",
        task_conditions=routes,
    )
    restored = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for routed, source in zip(restored.tasks(cache), sources, strict=True):
        assert routed.source == source
        payload, manifest = restored.judge().configuration(routed)
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in routed.public.prompt
        assert not manifest["release_eligible"]
        assert routed.public.prompt_format == source.public.prompt_format
        judge = recipe_judge(routed.condition.recipe, image=IMAGE)
        assert judge.revise(routed.revised) == routed.revised
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"canonical_solution": "changed"}))
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(routed.revised.model_copy(update={"upstream_test": "def check(): pass"}))
        body = canonical(adapter(model.adapter).prepare(model, routed.public, None).body)
        assert canonical(source.canonical_solution)[1:-1] not in body
        assert canonical(routed.revised.upstream_test)[1:-1] not in body


@pytest.mark.parametrize("number", RECIPES)
def test_authored_answers_pass_over_the_graph(pinned, number):
    _, sources = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(sources[number])
    calls = run_graph_control(task, judge, candidate(CORRECT[number]))
    assert len(calls) == 8


@pytest.mark.parametrize(
    ("number", "body"),
    [
        (
            79,
            "import numpy as np\nfor item in circuit.data:\n"
            "    _ = item.operation.definition\nreturn np.int64(len(circuit.data))",
        ),
        (95, REORDER_DISJOINT),
    ],
)
def test_annotation_and_independent_order_choices_pass(pinned, number, body):
    _, sources = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(sources[number])
    assert len(run_graph_control(task, judge, candidate(body))) == 8


@pytest.mark.parametrize(
    ("number", "body", "reason"),
    [
        *[
            (number, body, "count" if number in (79, 80) else "segments|circuit")
            for number, body in WRONG.items()
        ],
        (95, TOP_LEVEL_ONLY, "circuit"),
        (95, "return RemoveBarriers()(circuit)", "circuit"),
        (95, CHANGED_DEFINITION, "circuit"),
        (95, CHANGED_BASE_GATE, "circuit"),
        (95, MOVE_READ_BEFORE_WRITE, "circuit"),
        (99, FIRST_PARAM_ONLY, "circuit"),
        (99, DROP_NONGATE_PARAMS, "circuit"),
        (99, RECURSIVE_UNBOUND, "circuit"),
        (79, "n = len(circuit.data)\ncircuit.data.clear()\nreturn n", "changed the input"),
        (80, "return bool(len(circuit.data))", "integer"),
        (74, CORRECT[74].replace("parts[-1].append(item)", "parts[-1].x(0)"), "circuit"),
    ],
)
def test_wrong_answers_fail_over_the_graph(pinned, number, body, reason):
    _, sources = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(sources[number])
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(task, judge, candidate(body))


def authored_completion(body, entry):
    return IMPORTS + f"def {entry}(circuit):\n" + indent(body + "\n", "    ")


def candidate(body):
    namespace = {}
    exec(
        compile(authored_completion(body, "make"), "<authored-circuit-inspection>", "exec"),
        namespace,
    )
    return namespace["make"]
