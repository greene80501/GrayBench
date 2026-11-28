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

RECIPES = {3: "qhe3-ghz-raster-graph-v1", 81: "qhe81-qasm2-bell-conversion-graph-v1"}
ARGS = {3: "drawing=False", 81: "source=None"}
GHZ = """qc = QuantumCircuit(3, 3)
qc.h(0)
qc.cx(0, 1)
qc.cx(0, 2)
qc.measure(range(3), range(3))
if not drawing:
    return qc
import matplotlib
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.pyplot import close
with matplotlib.rc_context(rc=matplotlib.rcParamsDefault):
    figure = qc.draw(output='mpl', style='iqp', fold=8, reverse_bits=False,
                     with_layout=False, cregbundle=False)
    figure.set_dpi(48)
    canvas = FigureCanvasAgg(figure)
    canvas.draw()
    raster = np.asarray(canvas.buffer_rgba()).copy()
    close(figure)
return qc, raster"""
QASM_TEXT = """OPENQASM 2.0;
include "qelib1.inc";
qreg q[2];
h q[0];
cx q[0], q[1];"""
QASM = """from qiskit import qasm2
if source is None:
    return QASM_TEXT
return qasm2.loads(source, include_path=(), strict=True)""".replace("QASM_TEXT", repr(QASM_TEXT))
GHZ_ALTERNATIVE = GHZ.replace(
    "QuantumCircuit(3, 3)", "QuantumCircuit(QuantumRegister(3, 'abc'), ClassicalRegister(3, 'out'))"
)
GHZ_ALTERNATIVE = GHZ_ALTERNATIVE.replace(
    "qc.h(0)\nqc.cx(0, 1)\nqc.cx(0, 2)",
    "from qiskit.circuit.library import HGate\n"
    "for _ in range(12):\n    qc.id(2)\nqc.append(HGate(label=''), [2])\n"
    "qc.cx(2, 1)\nqc.cx(1, 0)\nqc.global_phase = 0.27",
)
QASM_ALTERNATIVE = QASM.replace(
    repr(QASM_TEXT),
    repr("""// phi+
OPENQASM 2.0;
include"qelib1.inc";
qreg alice[1];
qreg bob[1];
qreg no_qubits[0];
creg spare[1];
creg no_bits[0];
u2(0, pi) bob[0];
id()bob[0];
barrier bob, alice, bob, alice;
CX bob, alice;
"""),
)


def authored(number, entry, body):
    return (
        "from qiskit import QuantumCircuit, QuantumRegister, ClassicalRegister\n"
        f"def {entry}({ARGS[number]}):\n" + indent(body + "\n", "    ")
    )


def implementation(number, body):
    scope = {}
    exec(compile(authored(number, "candidate", body), "<authored-artifact-control>", "exec"), scope)
    return scope["candidate"]


def check_scope(task):
    scope = {}
    exec(compile(task.upstream_test, "<trusted-artifact-check>", "exec"), scope)
    return scope


def test_artifact_recipes_freeze_exact_sources_and_references(pinned, model):
    cache, records = pinned
    sources = tuple(records[number] for number in RECIPES)
    example = Path(__file__).resolve().parents[1] / "examples"
    conditions = json.loads(
        (example / "qhe-protected-development-conditions.json").read_text(encoding="utf-8")
    )
    setup = build_setup(
        "Circuit artifacts",
        model,
        sources,
        IMAGE,
        extraction="unique_entrypoint_fence_v4",
        task_conditions={
            task_key(source): RecipeCondition.model_validate(conditions[task_key(source)])
            for source in sources
        },
    )
    frozen = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    for source, number, task in zip(sources, RECIPES, frozen.tasks(cache), strict=True):
        judge = recipe_judge(RECIPES[number], image=IMAGE)
        assert judge.revise(task.revised) == task.revised
        assert task.source == source
        payload, manifest = frozen.judge().configuration(task)
        assert payload["graph_transport"]["mode"] == "delta-v1"
        assert manifest["source_task_digest"] == source.digest and not manifest["release_eligible"]
        assert manifest["public_contract"] in task.public.prompt
        request = canonical(adapter(model.adapter).prepare(model, task.public, None).body)
        assert canonical(task.revised.upstream_test)[1:-1] not in request
        assert not extract(
            task.revised.canonical_solution, task.public, "unique_entrypoint_fence_v4"
        ).error
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(source.model_copy(update={"canonical_solution": "different"}))
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(task.revised.model_copy(update={"upstream_test": "different"}))


def mpl_available():
    pytest.importorskip("matplotlib")
    pytest.importorskip("pylatexenc")


@pytest.mark.parametrize("body", [GHZ, GHZ_ALTERNATIVE], ids=["standard", "equivalent-wide"])
def test_ghz_returns_exact_render_of_valid_measured_circuit(pinned, body):
    mpl_available()
    _, records = pinned
    judge = recipe_judge(RECIPES[3], image=IMAGE)
    calls = run_graph_control(judge.revise(records[3]), judge, implementation(3, body))
    assert calls == [((), {}), ((), {"drawing": False}), ((), {"drawing": True})]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        pytest.param(
            GHZ.replace("qc.measure(range(3), range(3))", "qc.measure(0, 0)"),
            "measurement",
            id="one-measurement",
        ),
        pytest.param(
            GHZ.replace("qc.measure(range(3), range(3))", "qc.measure(range(3), (0,2,1))"),
            "measurement",
            id="swapped-classical",
        ),
        pytest.param(
            GHZ.replace(
                "qc.measure(range(3), range(3))", "qc.z(2)\nqc.measure(range(3), range(3))"
            ),
            "state",
            id="ghz-phase",
        ),
        pytest.param(
            GHZ.replace("return qc, raster", "return qc, np.zeros_like(raster)"),
            "raster",
            id="blank",
        ),
        pytest.param(
            GHZ.replace(
                "figure = qc.draw", "other = qc.copy()\n    other.x(2)\n    figure = other.draw"
            ),
            "raster",
            id="different-circuit",
        ),
        pytest.param(GHZ.replace("if not drawing:", "if True:"), "tuple", id="no-drawing"),
        pytest.param(
            GHZ.replace(
                "qc.cx(0, 1)",
                "from qiskit.circuit.library import XGate\n"
                "qc.append(XGate(label='a' * 33).control(1), [0, 1])",
            ),
            "labels",
            id="controlled-base-label",
        ),
        pytest.param(
            GHZ.replace(
                "QuantumCircuit(3, 3)",
                "QuantumCircuit(QuantumRegister(3, ' '), ClassicalRegister(3, 'out'))",
            ),
            "labels",
            id="unrenderable-register",
        ),
    ],
)
def test_ghz_wrong_result_is_rejected(pinned, body, reason):
    mpl_available()
    _, records = pinned
    judge = recipe_judge(RECIPES[3], image=IMAGE)
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(judge.revise(records[3]), judge, implementation(3, body))


@pytest.mark.parametrize("body", [QASM, QASM_ALTERNATIVE], ids=["standard", "alternate-registers"])
def test_qasm_generation_and_conversion_use_real_source(pinned, body):
    _, records = pinned
    judge = recipe_judge(RECIPES[81], image=IMAGE)
    calls = run_graph_control(judge.revise(records[81]), judge, implementation(81, body))
    assert len(calls) == 8 and calls[0] == ((), {})
    assert len({args[0] for args, _ in calls[1:]}) == 7


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        pytest.param(
            QASM.replace("cx q[0], q[1];", "cz q[0], q[1];"), "state", id="wrong-bell-state"
        ),
        pytest.param(
            QASM.replace('include "qelib1.inc";', 'include "other.inc";'),
            "include",
            id="external-include",
        ),
        pytest.param(QASM.replace("qreg q[2]", "qreg q[999999]"), "bounded", id="declaration"),
        pytest.param(QASM.replace("h q[0];", "h q[0]; reset q[0];"), "operation", id="reset"),
        pytest.param(
            QASM.replace("qasm2.loads(source,", f"qasm2.loads({QASM_TEXT!r},"),
            "conversion",
            id="ignores-source",
        ),
        pytest.param(
            QASM.replace(
                "return qasm2.loads(source, include_path=(), strict=True)",
                "qc = qasm2.loads(source, include_path=(), strict=True)\n"
                "qc.z(0)\nqc.z(1)\nreturn qc",
            ),
            "conversion",
            id="adds-equivalent-action",
        ),
        pytest.param(
            QASM.replace(
                "return qasm2.loads(source, include_path=(), strict=True)",
                "from qiskit.circuit import Gate\n"
                "qc = qasm2.loads(source, include_path=(), strict=True)\n"
                "if qc.data[0].operation.name == 'h':\n"
                "    wrong = Gate('h', 1, [])\n"
                "    definition = QuantumCircuit(1)\n"
                "    definition.x(0)\n"
                "    wrong.definition = definition\n"
                "    qc.data[0] = qc.data[0].replace(operation=wrong)\n"
                "return qc",
            ),
            "conversion",
            id="same-name-wrong-gate",
        ),
        pytest.param(
            QASM.replace(
                "return qasm2.loads(source, include_path=(), strict=True)",
                "from qiskit.quantum_info import Statevector\n"
                "qc = qasm2.loads(source, include_path=(), strict=True)\n"
                "bell = QuantumCircuit(2)\n"
                "bell.h(0)\n"
                "bell.cx(0, 1)\n"
                "return qc if Statevector(qc).equiv(Statevector(bell)) else bell",
            ),
            "conversion",
            id="imports-only-bell-programs",
        ),
    ],
)
def test_qasm_wrong_source_or_roundtrip_is_rejected(pinned, body, reason):
    _, records = pinned
    judge = recipe_judge(RECIPES[81], image=IMAGE)
    with pytest.raises(AssertionError, match=reason):
        run_graph_control(judge.revise(records[81]), judge, implementation(81, body))
