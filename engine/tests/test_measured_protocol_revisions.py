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
    52: "qhe52-superdense-protocol-graph-v1",
    64: "qhe64-simon-period-distribution-graph-v1",
    67: "qhe67-chsh-measurement-graph-v1",
    91: "qhe91-bell-measurement-instruction-graph-v1",
}
ARGS = {52: "bitstring", 64: "s", 67: "alice, bob", 91: ""}
IMPORTS = """from math import pi
from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
"""
DENSE = """q = QuantumRegister(2, 'q')
c = ClassicalRegister(2, 'measure')
qc = QuantumCircuit(q, c)
qc.h(0)
qc.cx(0, 1)
qc.barrier()
if bitstring[1] == '1':
    qc.z(0)
if bitstring[0] == '1':
    qc.x(0)
qc.barrier()
qc.cx(0, 1)
qc.h(0)
qc.measure([0, 1], [0, 1])
return qc"""
SIMON = """n = len(s)
secret = int(s, 2)
qc = QuantumCircuit(QuantumRegister(2*n, 'q'), ClassicalRegister(n, 'c'))
qc.h(range(n))
for wire in range(n):
    qc.cx(wire, n + wire)
if secret:
    pivot = (secret & -secret).bit_length() - 1
    for wire in range(n):
        if secret >> wire & 1:
            qc.cx(pivot, n + wire)
qc.h(range(n))
qc.measure(range(n), range(n))
return qc"""
CHSH = """qc = QuantumCircuit(2, 2)
qc.h(0)
qc.cx(0, 1)
qc.ry(-pi/2 if alice else 0, 0)
qc.measure(0, 0)
qc.ry(pi/4 if bob else -pi/4, 1)
qc.measure(1, 1)
return qc"""
BELL = """qc = QuantumCircuit(2, 2, name='bell_instruction')
qc.h(0)
qc.cx(0, 1)
qc.measure([0, 1], [0, 1])
return qc.to_instruction()"""
CORRECT = {52: DENSE, 64: SIMON, 67: CHSH, 91: BELL}
ALTERNATIVE = {
    52: DENSE.replace("qc.h(0)\nqc.cx(0, 1)", "qc.h(1)\nqc.cx(1, 0)", 1)
    .replace("qc.barrier()\n", "")
    .replace("qc.z(0)", "qc.s(0)\n    qc.s(0)"),
    64: SIMON.replace("qc.h(range(n))\nqc.measure", "qc.x(n)\nqc.h(range(n))\nqc.measure"),
    67: CHSH.replace("qc.h(0)\nqc.cx(0, 1)", "qc.h(1)\nqc.cx(1, 0)").replace(
        "qc.measure(0, 0)", "qc.rz(.17, 0)\nqc.measure(0, 0)"
    ),
    91: BELL.replace("qc.h(0)\nqc.cx(0, 1)", "qc.h(1)\nqc.cx(1, 0)"),
}
WRONG = {
    52: "if bitstring == '11':\n    bitstring = '00'\n" + DENSE,
    64: """n = len(s)
qc = QuantumCircuit(QuantumRegister(2*n, 'q'), ClassicalRegister(n, 'c'))
qc.measure(range(n), range(n))
return qc""",
    67: "alice, bob = 0, 1\n" + CHSH,
    91: BELL.replace("bell_instruction", "wrong_name"),
}
SIMON_DISTRIBUTION_SHORTCUT = """n = len(s)
secret = int(s, 2)
qc = QuantumCircuit(QuantumRegister(2*n, 'q'), ClassicalRegister(n, 'c'))
if secret == 0:
    qc.h(range(n))
else:
    pivot = (secret & -secret).bit_length() - 1
    for wire in range(n):
        if wire != pivot:
            qc.h(wire)
            if secret >> wire & 1:
                qc.cx(wire, pivot)
qc.measure(range(n), range(n))
return qc"""
DENSE_DIRECT_WRITE = """qc = QuantumCircuit(QuantumRegister(2), ClassicalRegister(2, 'measure'))
for wire, bit in enumerate(reversed(bitstring)):
    if bit == '1':
        qc.x(wire)
qc.measure([0, 1], [0, 1])
return qc"""
SIMON_REVERSED_REGISTER = SIMON.replace(
    "qc = QuantumCircuit(QuantumRegister(2*n, 'q'), ClassicalRegister(n, 'c'))",
    "qc = QuantumCircuit(2*n)\n"
    "register = ClassicalRegister(n, 'c')\n"
    "qc.add_bits(list(reversed(list(register))))\n"
    "qc.add_register(register)",
)
BELL_UNBOUND_INSTRUCTION = BELL.replace(
    "return qc.to_instruction()",
    "from qiskit.circuit import Instruction, Parameter\n"
    "instruction = Instruction('bell_instruction', 2, 2, [Parameter('unused')])\n"
    "instruction.definition = qc\n"
    "return instruction",
)
PACKED_LOCAL = {
    52: DENSE.replace(
        "q = QuantumRegister",
        "import numpy as np\nfrom qiskit.circuit.library import UnitaryGate, XGate, ZGate\n"
        "q = QuantumRegister",
    )
    .replace("qc.z(0)", "qc.append(UnitaryGate(np.kron(np.eye(2), ZGate().to_matrix())), [0, 1])")
    .replace("qc.x(0)", "qc.append(UnitaryGate(np.kron(np.eye(2), XGate().to_matrix())), [0, 1])"),
    67: """import numpy as np
from qiskit.circuit.library import RYGate, UnitaryGate
qc = QuantumCircuit(2, 2)
qc.h(0)
qc.cx(0, 1)
a = RYGate(-pi/2 if alice else 0).to_matrix()
b = RYGate(pi/4 if bob else -pi/4).to_matrix()
qc.append(UnitaryGate(np.kron(b, a)), [0, 1])
qc.measure([0, 1], [0, 1])
return qc""",
}
BELL_NESTED = """inner = QuantumCircuit(2, 2, name='inner')
inner.h(1)
inner.cx(1, 0)
inner.measure([0, 1], [0, 1])
outer = QuantumCircuit(2, 2, name='bell_instruction')
outer.append(inner.to_instruction(), [1, 0], [1, 0])
return outer.to_instruction()"""


def test_measured_recipes_freeze_exact_source_and_shared_example(pinned, model):
    cache, pinned_tasks = pinned
    sources = tuple(pinned_tasks[number] for number in RECIPES)
    example = Path(__file__).resolve().parents[1] / "examples"
    records = json.loads(
        (example / "qhe-protected-development-conditions.json").read_text(encoding="utf-8")
    )
    routes = {
        task_key(source): RecipeCondition.model_validate(records[task_key(source)])
        for source in sources
    }
    assert tuple(route.recipe for route in routes.values()) == tuple(RECIPES.values())
    setup = build_setup(
        "Measured protocol conditions",
        model,
        sources,
        IMAGE,
        extraction="unique_entrypoint_fence_v4",
        task_conditions=routes,
    )
    frozen = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for task, source in zip(frozen.tasks(cache), sources, strict=True):
        payload, manifest = frozen.judge().configuration(task)
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert task.source == source
        assert task.public.prompt_format == source.public.prompt_format
        assert manifest["source_task_digest"] == source.digest
        assert manifest["public_contract"] in task.public.prompt
        assert not manifest["release_eligible"]
        judge = recipe_judge(task.condition.recipe, image=IMAGE)
        assert judge.revise(task.revised) == task.revised
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"canonical_solution": "different"}))
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(task.revised.model_copy(update={"upstream_test": "def check(): pass"}))
        request = canonical(adapter(model.adapter).prepare(model, task.public, None).body)
        assert canonical(source.canonical_solution)[1:-1] not in request
        assert canonical(task.revised.upstream_test)[1:-1] not in request


@pytest.mark.parametrize("number", RECIPES)
def test_pinned_and_equivalent_circuit_controls(pinned, number):
    _, sources = pinned
    source = sources[number]
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(source)
    payload = extract(source.canonical_solution, task.public, "unique_entrypoint_fence_v4")
    assert not payload.error
    authored = [CORRECT[number], ALTERNATIVE[number]]
    if number in PACKED_LOCAL:
        authored.append(PACKED_LOCAL[number])
    if number == 64:
        authored.append(
            SIMON_REVERSED_REGISTER.replace(
                "qc.measure(range(n), range(n))", "qc.measure(range(n), list(register))"
            )
        )
    if number == 91:
        authored.append(BELL_NESTED)
    candidates = [payload.public_prefix + payload.code] + [
        authored_completion(number, body, source.public.entry_point) for body in authored
    ]
    for code in candidates:
        calls = run_graph_control(task, judge, compile_answer(code, source.public.entry_point))
        if number == 52:
            assert {args[0] for args, _ in calls} == {"00", "01", "10", "11"}
        elif number == 64:
            expected = {f"{s:0{n}b}" for n in range(1, 5) for s in range(1 << n)}
            assert len(calls) == 30
            assert {args[0] for args, _ in calls} == expected
        elif number == 67:
            assert {args for args, _ in calls} == {(0, 0), (0, 1), (1, 0), (1, 1)}
        else:
            assert calls == [((), {})]


@pytest.mark.parametrize(
    ("number", "body", "reason"),
    [
        *[(n, WRONG[n], "superdense|Simon|CHSH|instruction name") for n in RECIPES],
        (52, DENSE_DIRECT_WRITE, "superdense"),
        pytest.param(52, DENSE.replace("qc.z(0)", "qc.z(1)"), "superdense", id="receiver-encoding"),
        pytest.param(
            52,
            DENSE.replace(
                "qc.measure([0, 1], [0, 1])",
                "if bitstring == '00':\n    qc.cx(0, 1)\nqc.measure([0, 1], [0, 1])",
            ),
            "superdense",
            id="decoder-labels",
        ),
        (
            52,
            DENSE.replace("qc.measure([0, 1], [0, 1])", "qc.measure([0, 1], [1, 0])"),
            "measurement",
        ),
        (64, SIMON_DISTRIBUTION_SHORTCUT, "Simon"),
        (64, SIMON_REVERSED_REGISTER, "measurement"),
        pytest.param(
            64,
            SIMON_REVERSED_REGISTER.replace("return qc", "qc.clbits.reverse()\nreturn qc"),
            "measurement",
            id="simon-reversed-register-cache",
        ),
        (64, SIMON.replace("if secret:", "if False:"), "collision promise"),
        pytest.param(
            64,
            SIMON.replace("qc.h(range(n))", "if n > 1:\n    qc.cx(n, n+1)\nqc.h(range(n))", 1),
            "Simon oracle",
            id="simon-nonzero-target",
        ),
        pytest.param(
            64,
            SIMON.replace("if secret:\n", "if not secret:\n    qc.cx(0, n)\nif secret:\n"),
            "collision promise",
            id="simon-zero-secret",
        ),
        (
            64,
            SIMON.replace("ClassicalRegister(n, 'c')", "ClassicalRegister(n, 'result')"),
            "register",
        ),
        (67, CHSH.replace("qc.measure(0, 0)", "qc.measure(0, 0)\nqc.x(0)"), "terminal"),
        (67, CHSH.replace("pi/4 if bob else -pi/4", "-pi/4 if bob else pi/4"), "CHSH"),
        pytest.param(
            67,
            CHSH.replace("-pi/2", "pi/2").replace(
                "pi/4 if bob else -pi/4", "-pi/4 if bob else pi/4"
            ),
            "CHSH",
            id="chsh-observable-mirror",
        ),
        (91, BELL.replace("qc.measure([0, 1], [0, 1])", "qc.measure(0, 0)"), "measurement"),
        (91, BELL.replace("qc.cx(0, 1)", "qc.cx(0, 1)\nqc.z(1)"), "Bell state"),
        pytest.param(91, BELL_UNBOUND_INSTRUCTION, "Unbound", id="unbound-instruction"),
    ],
)
def test_wrong_measurement_and_protocol_controls(pinned, number, body, reason):
    _, sources = pinned
    judge = recipe_judge(RECIPES[number], image=IMAGE)
    task = judge.revise(sources[number])
    submit = compile_answer(authored_completion(number, body, "make"), "make")
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(task, judge, submit)


def authored_completion(number, body, entry):
    return IMPORTS + f"def {entry}({ARGS[number]}):\n" + indent(body + "\n", "    ")


def compile_answer(code, entry):
    namespace = {}
    exec(compile(code, "<authored-measured-protocol>", "exec"), namespace)
    return namespace[entry]
