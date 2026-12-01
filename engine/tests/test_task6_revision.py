import json
import os
from pathlib import Path
from textwrap import indent

import pytest
from provider_fixtures import fixture_settings

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.datasets import KNOWN_FINDINGS, KNOWN_FINDINGS_V2, load_suite
from graybench.evaluation_recipes import recipe_judge
from graybench.graph_anchors import PublicAnchorRegistry
from graybench.graph_delta import DeltaGraphArena
from graybench.graph_limits import GraphLimits
from graybench.graph_rpc import validate_root_shapes
from graybench.graph_wire import GraphArena
from graybench.identity import canonical
from graybench.providers import BUILTINS, Ollama, adapter
from graybench.task6_revision import TRACK

IMAGE = "sha256:" + "b" * 64
WIDTHS = [1, 5, 2, 6, 4, 3, 1, 5]
CONSTANT = "circuit = QuantumCircuit(5)\ncircuit.x(0)\nreturn circuit"


@pytest.fixture(scope="module", params=["normal", "hard"])
def source(request):
    cache = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cache:
        pytest.skip("Pinned task cache required")
    return next(
        task
        for task in load_suite(request.param, Path(cache))
        if task.public.task_id == "qiskitHumanEval/6"
    )


def authored(task, body):
    prefix = (
        task.public.prompt
        if task.public.suite == "normal"
        else "from qiskit import QuantumCircuit\ndef create_state_prep(num_qubits):\n"
    )
    namespace = {}
    exec(compile(prefix + "\n" + indent(body, "    ") + "\n", "authored-Task6", "exec"), namespace)
    return namespace


def checker(task, namespace=None):
    namespace = {} if namespace is None else namespace
    exec(compile(task.upstream_test, "trusted-Task6", "exec"), namespace)
    return namespace["check"]


def test_pinned_check_passes_the_width_ignoring_control(source):
    pytest.importorskip("qiskit")
    namespace = authored(source, CONSTANT)
    candidate = namespace[source.public.entry_point]
    checked = checker(source, namespace)
    if source.public.suite == "normal":
        checked(candidate)
    assert candidate(2).num_qubits == 5
    assert KNOWN_FINDINGS[6]
    assert 6 not in KNOWN_FINDINGS_V2


def test_recipe_binds_the_same_public_requirement_without_exposing_controls(source, model):
    judge = recipe_judge(TRACK, image=IMAGE)
    task = judge.revise(source)
    assert judge.revise(task) == task
    assert "1 through 6" in task.public.prompt
    assert "basis index 1" in task.public.prompt
    assert "classical bits" in task.public.prompt
    assert source.public.prompt_format == task.public.prompt_format
    if source.public.suite == "normal":
        assert task.public.prompt.startswith(source.public.prompt.split('    """', 1)[0])
    for change in (
        source.model_copy(update={"upstream_test": "def check(candidate): pass"}),
        task.model_copy(update={"upstream_difficulty": "edited"}),
        task.model_copy(update={"public": task.public.model_copy(update={"prompt": "edited"})}),
    ):
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(change)
    with pytest.raises(ValueError, match="Revise"):
        judge.configuration(source)
    setup = build_setup("task6-fixture", model, (source,), IMAGE, evaluation_recipe=TRACK)
    restored = CampaignSetup.model_validate_json(setup.model_dump_json())
    assert restored.tasks(Path(os.environ["GRAYBENCH_TEST_CACHE"])) == (task,)
    request = Ollama().prepare(model, task.public, None)
    key = f"{task.public.suite}/{task.public.task_id}"
    assert setup.protocol.request_digests[key] == request.digest
    assert request.body["messages"] == [{"role": "user", "content": task.public.prompt}]
    for name in BUILTINS:
        selected_model = model.model_copy(
            update={
                "adapter": name,
                "settings": fixture_settings(name),
                "base_url": "http://localhost:11434"
                if name == "ollama"
                else "https://example.test",
            }
        )
        prepared = adapter(name).prepare(selected_model, task.public, None)
        body = json.dumps(prepared.body)
        assert json.dumps(task.public.prompt)[1:-1] in body
        assert json.dumps(task.upstream_test)[1:-1] not in body
        assert json.dumps(source.canonical_solution)[1:-1] not in body
    payload, manifest = restored.judge().configuration(task)
    assert payload["graph_transport"]["mode"] == "delta-v1"
    assert payload["graph_transport"]["wire_bytes"] == 16 * 1024 * 1024
    assert manifest["source_task_digest"] == source.digest
    assert manifest["qiskit_version"] == "2.4.2"
    assert manifest["release_eligible"] is False
    with pytest.raises(ValueError, match="frozen graph byte bounds"):
        recipe_judge(TRACK, image=IMAGE, output_limit=1024**2)
    with pytest.raises(ValueError, match="without additional observations"):
        recipe_judge(TRACK, image=IMAGE, trusted_observation_policy="unrelated")


@pytest.mark.parametrize(
    "body",
    [
        "circuit = QuantumCircuit(num_qubits)\ncircuit.x(0)\nreturn circuit",
        "circuit = QuantumCircuit(num_qubits)\ncircuit.prepare_state(1)\nreturn circuit",
        "circuit = QuantumCircuit(num_qubits)\ncircuit.initialize(1)\nreturn circuit",
        "circuit = QuantumCircuit(num_qubits)\ncircuit.h(0)\ncircuit.reset(0)\n"
        "circuit.rx(3.141592653589793, 0)\ncircuit.global_phase = 0.37\nreturn circuit",
        "from qiskit import QuantumRegister\n"
        "circuit = QuantumCircuit(QuantumRegister(num_qubits, 'named'))\n"
        "inner = QuantumCircuit(1)\ninner.x(0)\ncircuit.append(inner.to_instruction(), [0])\n"
        "return circuit",
        "import numpy as np\ncircuit = QuantumCircuit(num_qubits)\n"
        "indexes = np.arange(2**num_qubits) ^ 1\n"
        "circuit.unitary(np.eye(2**num_qubits, dtype=complex)[indexes], range(num_qubits))\n"
        "return circuit",
        "circuit = QuantumCircuit(num_qubits, name='reset')\ncircuit.x(0)\nreturn circuit",
        "circuit = QuantumCircuit(num_qubits, name='kraus')\ncircuit.x(0)\nreturn circuit",
        "from qiskit.circuit import Instruction\ncircuit = QuantumCircuit(num_qubits)\n"
        "inner = QuantumCircuit(1)\ninner.x(0)\n"
        "wrapped = Instruction('kraus', 1, 0, [])\nwrapped.definition = inner\n"
        "circuit.append(wrapped, [0])\nreturn circuit",
        "import numpy as np\nfrom qiskit.quantum_info import Kraus\n"
        "circuit = QuantumCircuit(num_qubits)\n"
        "channel = Kraus([np.array([[0, 0], [1, 0]]), np.array([[0, 0], [0, 1]])])\n"
        "circuit.append(channel.to_instruction(), [0])\nreturn circuit",
        "import numpy as np\nfrom qiskit.circuit import Instruction\n"
        "circuit = QuantumCircuit(num_qubits)\n"
        "identity = np.eye(2**(num_qubits - 1))\n"
        "matrices = [np.kron(identity, op) for op in ([[0, 0], [1, 0]], [[0, 0], [0, 1]])]\n"
        "circuit.append(Instruction('kraus', num_qubits, 0, matrices), range(num_qubits))\n"
        "return circuit",
        "circuit = QuantumCircuit(num_qubits)\nif num_qubits == 1:\n    circuit.x(0)\n"
        "else:\n    inner = QuantumCircuit(2)\n    inner.x(1)\n"
        "    circuit.append(inner.to_instruction(), [num_qubits - 1, 0])\nreturn circuit",
        "from qiskit.circuit import Gate\nfrom qiskit.circuit.library import QFT\n"
        "circuit = QuantumCircuit(num_qubits)\n"
        "inner = QFT(1)\ninner.h(0)\ninner.x(0)\n"
        "wrapped = Gate('sdk-definition', 1, [])\nwrapped.definition = inner\n"
        "circuit.append(wrapped, [0])\nreturn circuit",
    ],
    ids=[
        "x",
        "prepare-state",
        "initialize",
        "reset-rotation",
        "nested-instruction",
        "dense",
        "outer-reset-name",
        "outer-kraus-name",
        "nested-kraus-name",
        "replace-state-kraus",
        "dense-replace-state-kraus",
        "reversed-composite-operands",
        "registered-circuit-definition",
    ],
)
@pytest.mark.filterwarnings("ignore:The class .*QFT.* is deprecated:DeprecationWarning")
def test_correct_alternatives_pass_all_widths_through_graph(source, body):
    pytest.importorskip("qiskit")
    judge = recipe_judge(TRACK, image=IMAGE)
    task = judge.revise(source)
    payload, _ = judge.configuration(task)
    limits = GraphLimits.from_record(payload["graph_limits"])
    anchors = PublicAnchorRegistry.capture()
    trusted, candidate = (
        DeltaGraphArena(
            GraphArena(side=side, session="qhe6-probe", limits=limits, anchors=anchors),
            wire_limit=limits.message_bytes,
        )
        for side in ("judge", "candidate")
    )
    answer = authored(task, body)[task.public.entry_point]
    widths = []

    def proxy(*, num_qubits):
        widths.append(num_qubits)
        sequence = len(widths)
        call = trusted.snapshot(
            {"args": (), "kwargs": {"num_qubits": num_qubits}}, sequence=sequence
        )
        prepared = candidate.prepare(json.loads(canonical(call)), sequence=sequence)
        validate_root_shapes(prepared.snapshot)
        incoming = candidate.commit(prepared)
        circuit = answer(**incoming["kwargs"])
        response = candidate.snapshot(
            {**incoming, "result": circuit, "exception_args": None}, sequence=sequence
        )
        prepared = trusted.prepare(json.loads(canonical(response)), sequence=sequence)
        validate_root_shapes(prepared.snapshot, response=True, raised=None)
        return trusted.commit(prepared)["result"]

    checker(task)(proxy)
    assert widths == WIDTHS


@pytest.mark.parametrize(
    "body,reason",
    [
        (CONSTANT, "Incorrect circuit width"),
        ("return QuantumCircuit(num_qubits)", "Incorrect prepared basis state"),
        (
            "circuit = QuantumCircuit(num_qubits)\ncircuit.x(num_qubits - 1)\nreturn circuit",
            "Incorrect prepared basis state",
        ),
        (
            "circuit = QuantumCircuit(num_qubits, 1)\ncircuit.x(0)\nreturn circuit",
            "Classical bits",
        ),
        (
            "circuit = QuantumCircuit(num_qubits)\nif num_qubits > 1:\n"
            "    circuit.h(0)\n    circuit.cx(0, 1)\n    circuit.reset(1)\n"
            "else:\n    circuit.x(0)\nreturn circuit",
            "Incorrect prepared basis state",
        ),
        (
            "from qiskit.circuit import Parameter\ncircuit = QuantumCircuit(num_qubits)\n"
            "circuit.rx(Parameter('theta'), 0)\nreturn circuit",
            "Unbound parameters",
        ),
        (
            "import numpy as np\nfrom qiskit.circuit.library import UnitaryGate\n"
            "circuit = QuantumCircuit(num_qubits)\n"
            "circuit.append(UnitaryGate(np.diag([2, 1]), check_input=False), [0])\n"
            "circuit.append(UnitaryGate(np.diag([0.5, 1]), check_input=False), [0])\n"
            "circuit.x(0)\nreturn circuit",
            "Nonunitary gate",
        ),
        (
            "from qiskit.circuit import Instruction\ncircuit = QuantumCircuit(num_qubits)\n"
            "matrices = [[['0', '0'], ['1', '0']], [['0', '0'], ['0', '1']]]\n"
            "circuit.append(Instruction('kraus', 1, 0, matrices), [0])\nreturn circuit",
            "Non-numeric operation matrix",
        ),
        ("return [0, 1]", "Expected a QuantumCircuit"),
        (
            "circuit = QuantumCircuit(num_qubits)\n"
            "seen = getattr(create_state_prep, 'seen', set())\n"
            "if num_qubits not in seen:\n    circuit.x(0)\n"
            "create_state_prep.seen = seen | {num_qubits}\nreturn circuit",
            "Incorrect prepared basis state at width 1",
        ),
    ],
    ids=[
        "constant",
        "zero",
        "endianness",
        "classical",
        "mixed",
        "unbound",
        "nonunitary",
        "string-kraus",
        "wrong-type",
        "history",
    ],
)
def test_wrong_answers_fail_the_separate_condition(source, body, reason):
    pytest.importorskip("qiskit")
    task = recipe_judge(TRACK, image=IMAGE).revise(source)
    with pytest.raises(AssertionError, match=reason):
        checker(task)(authored(task, body)[task.public.entry_point])


def test_wrong_trusted_sdk_version_stops_before_candidate_call(source, monkeypatch):
    pytest.importorskip("qiskit")
    task = recipe_judge(TRACK, image=IMAGE).revise(source)
    monkeypatch.setattr("importlib.metadata.version", lambda _: "2.5.0")

    def not_called(**_):
        pytest.fail("Candidate was called against an unqualified runtime")

    with pytest.raises(RuntimeError, match="Expected Qiskit 2.4.2"):
        checker(task)(not_called)
