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
    10: "qhe10-xx-level-one-basis-graph-v1",
    17: "qhe17-exact-unrolled-basis-graph-v1",
    84: "qhe84-controlled-unitary-action-graph-v1",
    89: "qhe89-two-control-h-action-graph-v1",
    90: "qhe90-disjoint-control-composite-graph-v1",
    118: "qhe118-c3sx-placement-action-graph-v1",
}
IMPORTS = """import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.circuit.library import C3SXGate, CXGate, HGate, U3Gate, XGate
from qiskit.quantum_info import Operator
"""
CORRECT = {
    10: "qc = QuantumCircuit(2)\nqc.x([0,1])\nreturn qc",
    17: """return transpile(circuit, basis_gates=['cx', 'id', 'rz', 'sx', 'x', 'u'],
                 optimization_level=0, seed_transpiler=42)""",
    84: "qc = QuantumCircuit(2)\nqc.append(U3Gate(.4,.2,-.1).control(), [0,1])\nreturn qc",
    89: "qc = QuantumCircuit(3)\nqc.append(HGate().control(2), [0,1,2])\nreturn qc",
    90: """qc = QuantumCircuit(4)
base = QuantumCircuit(2)
base.x(0)
base.h(1)
qc.append(base.to_gate().control(2), [0,3,1,2])
return qc""",
    118: "qc = QuantumCircuit(4)\nqc.append(C3SXGate(), [0,1,2,3])\nreturn qc",
}
ALTERNATIVE = {
    10: """qc = QuantumCircuit(2)
pair = QuantumCircuit(2)
pair.h(0)
pair.z(0)
pair.h(0)
pair.x(1)
pair.append(CXGate(_base_label='display'), [0, 1])
pair.cx(0, 1)
qc.append(pair.to_gate(), [0, 1])
qc.global_phase = 0.41
return qc""",
    17: """translated = transpile(circuit, basis_gates=['cx', 'id', 'rz', 'sx', 'x', 'u'],
                       optimization_level=1, seed_transpiler=42)
circuit.data = translated.data
circuit.global_phase = translated.global_phase
if circuit.num_qubits > 1:
    circuit.append(CXGate(_base_label='display'), [0, 1])
    circuit.cx(0, 1)
return circuit""",
    84: "qc = QuantumCircuit(2)\nqc.cz(0,1)\nqc.global_phase = 0.27\nreturn qc",
    89: """matrix = np.eye(8, dtype=complex)
matrix[np.ix_([3,7],[3,7])] = np.array([[1,1],[1,-1]]) / np.sqrt(2)
qc = QuantumCircuit(3)
qc.unitary(matrix, [0,1,2])
return qc""",
    90: """qc = QuantumCircuit(4)
qc.append(HGate().control(2), [0,3,2])
qc.append(XGate().control(2), [0,3,1])
return qc""",
    118: """qc = QuantumCircuit(6)
qc.x(5)
qc.append(C3SXGate(_base_label='display'), [0,1,2,3])
qc.x(5)
qc.global_phase = 0.2
return qc""",
}
WRONG = {
    10: """qc = QuantumCircuit(2)
qc.unitary(np.fliplr(np.eye(4)), [0,1])
return qc""",
    17: "circuit.data.clear()\nreturn circuit",
    84: "qc = QuantumCircuit(2)\nqc.append(U3Gate(.4,.2,-.1), [1])\nreturn qc",
    89: CORRECT[89].replace(".control(2)", ".control(2, ctrl_state=1)"),
    90: CORRECT[90].replace("[0,3,1,2]", "[0,3,2,1]"),
    118: CORRECT[118]
    .replace("QuantumCircuit(4)", "QuantumCircuit(5)")
    .replace("return qc", "qc.x(4)\nreturn qc"),
}


def authored(number, entry, body):
    arguments = "circuit" if number == 17 else ""
    return IMPORTS + f"def {entry}({arguments}):\n" + indent(body + "\n", "    ")


def compile_answer(code, entry):
    namespace = {}
    exec(compile(code, "<authored-gate-action>", "exec"), namespace)
    return namespace[entry]


def test_gate_basis_routes_freeze_both_pinned_ancestries(pinned, model):
    cache, records = pinned
    sources = tuple(records[number] for number in RECIPES)
    example = Path(__file__).resolve().parents[1] / "examples"
    rows = json.loads(
        (example / "qhe-protected-development-conditions.json").read_text(encoding="utf-8")
    )
    setup = build_setup(
        "Gate action and basis",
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
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert task.source == source and not manifest["release_eligible"]
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in task.public.prompt
        assert judge.revise(task.revised) == task.revised
        request = canonical(adapter(model.adapter).prepare(model, task.public, None).body)
        assert canonical(task.revised.upstream_test)[1:-1] not in request
        assert not extract(
            task.revised.canonical_solution, task.public, "unique_entrypoint_fence_v4"
        ).error
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"canonical_solution": "different"}))
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(task.revised.model_copy(update={"upstream_test": "different"}))


@pytest.mark.parametrize("number", RECIPES)
def test_references_and_equivalent_gate_controls(pinned, number):
    _, records = pinned
    source = records[number]
    entry = source.public.entry_point
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    revised = judge.revise(source)
    extracted = extract(revised.canonical_solution, revised.public, "unique_entrypoint_fence_v4")
    assert not extracted.error
    cases = [
        extracted.public_prefix + extracted.code,
        authored(number, entry, CORRECT[number]),
        authored(number, entry, ALTERNATIVE[number]),
    ]
    for code in cases:
        calls = run_graph_control(revised, judge, compile_answer(code, entry))
        assert len(calls) == (8 if number == 17 else 1)
        if number == 17:
            assert {args[0].num_qubits for args, _ in calls} == {1, 2, 3, 4}


def test_xx_runs_the_published_level_one_transpiler(pinned, monkeypatch):
    from qiskit.transpiler import preset_passmanagers

    create = preset_passmanagers.generate_preset_pass_manager
    settings = []

    def create_manager(**options):
        settings.append(options)
        return create(**options)

    monkeypatch.setattr(preset_passmanagers, "generate_preset_pass_manager", create_manager)
    _, records = pinned
    judge = recipe_judge(RECIPES[10], image=IMAGE)
    code = authored(10, "candidate", CORRECT[10])
    run_graph_control(judge.revise(records[10]), judge, compile_answer(code, "candidate"))
    assert settings == [
        {"optimization_level": 1, "basis_gates": ["u", "cx"], "seed_transpiler": 42}
    ]


@pytest.mark.parametrize(
    ("number", "body", "reason"),
    [
        (10, WRONG[10], "basis"),
        pytest.param(
            10,
            "qc = QuantumCircuit(2)\nqc.x([0,1])\n"
            "for _ in range(2):\n    qc.append(CXGate(ctrl_state=0), [0,1])\nreturn qc",
            "basis",
            id="open-cx-basis",
        ),
        (17, WRONG[17], "action"),
        (84, WRONG[84], "control"),
        (89, WRONG[89], "action"),
        (90, WRONG[90], "action"),
        (118, WRONG[118], "action"),
        (17, "return circuit", "basis"),
        (84, "return QuantumCircuit(2)", "nontrivial"),
        (84, CORRECT[84].replace("[0,1]", "[1,0]"), "control"),
        pytest.param(
            84,
            """from qiskit.circuit.library import UnitaryGate
qc = QuantumCircuit(2)
qc.cz(0, 1)
for _ in range(20):
    shrink = np.diag([1, 1 - 4e-11, 1, 1 - 4e-11])
    qc.append(UnitaryGate(shrink, check_input=False), [0, 1])
return qc""",
            "unitary",
            id="accumulating-nonunitarity",
        ),
        pytest.param(
            89,
            """from qiskit.circuit import ControlledGate
from qiskit.circuit.library import UnitaryGate
definition = QuantumCircuit(3)
for diagonal in ((2, .5), (.5, 2)):
    definition.append(UnitaryGate(np.diag(diagonal), check_input=False), [1])
definition.append(HGate().control(2), range(3))
wrapped = ControlledGate('hidden', 3, [], num_ctrl_qubits=2,
                         definition=definition, base_gate=HGate())
qc = QuantumCircuit(3)
qc.append(wrapped, range(3))
return qc""",
            "unitary",
            id="nonunitary-controlled-definition",
        ),
        (90, CORRECT[90].replace("[0,3,1,2]", "[0,1,2,3]"), "action"),
        (
            118,
            "qc = QuantumCircuit(4)\nqc.unitary(Operator(C3SXGate()).data, range(4))\nreturn qc",
            "C3SX",
        ),
        pytest.param(
            118,
            CORRECT[118].replace(
                "return qc",
                "qc.append(C3SXGate(_base_label='display'), range(4))\n"
                "qc.unitary(Operator(C3SXGate()).adjoint().data, range(4))\nreturn qc",
            ),
            "C3SX",
            id="second-labeled-c3sx",
        ),
    ],
)
def test_wrong_basis_or_action_fails(pinned, number, body, reason):
    _, records = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    candidate = compile_answer(authored(number, "candidate", body), "candidate")
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(judge.revise(records[number]), judge, candidate)
