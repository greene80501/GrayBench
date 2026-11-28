"""Check the declared request and state independently of stochastic outcomes."""

import io
import json
import os
import subprocess
from pathlib import Path

import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.circuit.library import UnitaryGate

from graybench.datasets import load_suite
from graybench.evaluation_recipes import recipe_judge
from graybench.task14_revision import CHECK, REQUIREMENT, TRACK

CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
IMAGE = "sha256:" + "a" * 64


@pytest.fixture
def checks():
    scope = {}
    exec(compile(CHECK, "<task14-trusted-check>", "exec"), scope)
    return scope


def bell(control=0):
    circuit = QuantumCircuit(2)
    circuit.h(control)
    circuit.cx(control, 1 - control)
    return circuit


def request(circuit):
    return {"circuit": circuit, "optimization_level": 1, "shots": 100}


def test_bell_request_accepts_multiple_gate_constructions_and_global_phase(checks):
    swapped = bell(1)
    swapped.global_phase = 0.3
    swapped.barrier()
    matrix = np.array([[1, 1, 0, 0], [0, 0, 1, 1], [0, 0, 1, -1], [1, -1, 0, 0]])
    composite = QuantumCircuit(2)
    composite.append(UnitaryGate(matrix / np.sqrt(2)), (0, 1))
    for circuit in (bell(), swapped, composite):
        assert checks["validate_request"](request(circuit)) is circuit


@pytest.mark.parametrize("change", ["relative_phase", "psi_plus", "product", "measured"])
def test_rejects_wrong_phase_support_state_or_measurement_ownership(checks, change):
    circuit = QuantumCircuit(2) if change == "product" else bell()
    if change == "relative_phase":
        circuit.z(1)
    elif change == "psi_plus":
        circuit.x(0)
    elif change == "measured":
        circuit.measure_all()
    with pytest.raises(AssertionError):
        checks["validate_request"](request(circuit))


@pytest.mark.parametrize(
    "change",
    [
        {"shots": 99},
        {"shots": 101},
        {"shots": 100.0},
        {"optimization_level": True},
        {"optimization_level": 2},
        {"backend": "alternate"},
    ],
)
def test_exact_configuration_has_no_favorable_coercion_or_extra_options(checks, change):
    with pytest.raises(AssertionError):
        checks["validate_request"]({**request(bell()), **change})


def test_a_fabricated_shot_list_cannot_be_a_sampling_request(checks):
    with pytest.raises(AssertionError):
        checks["validate_request"](["00", "11"] * 50)


@pytest.mark.parametrize("nested", [False, True])
def test_nonunitary_components_cannot_cancel_to_valid_preparation(checks, nested):
    gates = QuantumCircuit(2)
    for diagonal in ((2, 0.5), (0.5, 2)):
        gates.append(UnitaryGate(np.diag(diagonal), check_input=False), [0])
    if nested:
        circuit = bell()
        circuit.append(gates.to_gate(), [0, 1])
    else:
        circuit = gates.compose(bell())
    with pytest.raises(AssertionError, match="nonunitary"):
        checks["validate_request"](request(circuit))


def test_sampling_validation_accepts_all_identical_ideal_shots(checks):
    for label in ("00", "11"):
        checks["validate_samples"]([label] * 100)


@pytest.mark.parametrize("bad", [["00", "11"], ["00"] * 101, ["00"] * 99 + ["01"]])
def test_sampling_runtime_anomalies_are_not_candidate_assertions(checks, bad):
    with pytest.raises(RuntimeError):
        checks["validate_samples"](bad)


def test_a_trusted_sampler_assertion_cannot_be_scored_as_candidate_failure(checks):
    def broken_sampler(*args):
        raise AssertionError("runtime broke")

    checks["sample_request"] = broken_sampler
    with pytest.raises(RuntimeError, match="sampler"):
        checks["check"](lambda: request(bell()))


@pytest.mark.skipif(not CACHE, reason="Needs pinned QHE source")
@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_recipe_binds_changed_prompt_to_exact_source_before_generation(suite, model, checks):
    from graybench.campaign_setup import CampaignSetup, build_setup
    from graybench.evaluation_campaign import validate_cohort

    source = load_suite(suite, Path(CACHE))[14]
    judge = recipe_judge(TRACK, image=IMAGE)
    revised = judge.revise(source)
    assert revised.digest != source.digest and judge.revise(revised) == revised
    assert revised.public.prompt_format == source.public.prompt_format
    assert REQUIREMENT in revised.public.prompt
    with pytest.raises(ValueError, match="Revise"):
        judge.configuration(source)
    for changed in (
        source.model_copy(update={"canonical_solution": "    return None"}),
        source.model_copy(update={"upstream_test": "def check(candidate): pass"}),
        revised.model_copy(update={"upstream_test": "def check(candidate): pass"}),
    ):
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(changed)
    payload, manifest = judge.configuration(revised)
    assert payload["test"] == CHECK and manifest["source_task_digest"] == source.digest
    assert manifest["inner"]["protocol"] == "upstream-graph-v4"
    assert manifest["release_eligible"] is False
    setup = build_setup("bell-sampling-request", model, (source,), IMAGE, evaluation_recipe=TRACK)
    restored = CampaignSetup.model_validate_json(setup.model_dump_json())
    assert restored == setup
    tasks = restored.tasks(Path(CACHE))
    assert tasks == (revised,)
    validate_cohort(restored.protocol, tasks, restored.judge())
    code = (
        revised.public.prompt + revised.canonical_solution
        if suite == "normal"
        else revised.canonical_solution
    )
    scope = {}
    exec(code, scope)
    checks["validate_request"](scope["bell_each_shot"]())


@pytest.mark.skipif(
    not os.getenv("GRAYBENCH_TEST_SAMPLER_PYTHON"), reason="Needs pinned sampler interpreter"
)
def test_trusted_aer_run_has_fixed_measurement_register_and_preserves_input():
    script = """
import sys
from qiskit import QuantumCircuit, QuantumRegister
scope = {}
exec(compile(sys.stdin.read(), '<task14-trusted-check>', 'exec'), scope)
def sample(name):
    circuit = QuantumCircuit(QuantumRegister(2, name))
    circuit.h(0)
    circuit.cx(0, 1)
    result = scope['check'](lambda: {'circuit': circuit, 'optimization_level': 1, 'shots': 100})
    assert circuit.num_clbits == 0 and len(circuit.data) == 2
    return result
expected = sample('q')
actual = sample('meas')
assert len(actual) == 100 and actual == expected
"""
    process = subprocess.run(
        [os.environ["GRAYBENCH_TEST_SAMPLER_PYTHON"], "-I", "-c", script],
        input=CHECK,
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    assert process.returncode == 0, process.stderr


@pytest.mark.skipif(not CACHE, reason="Needs pinned QHE source")
def test_graph_worker_starts_task14_check_and_calls_candidate(tmp_path, monkeypatch, capsys):
    from graybench import upstream_graph_process

    source = load_suite("normal", Path(CACHE))[14]
    judge = recipe_judge(TRACK, image=IMAGE)
    payload, _ = judge.configuration(judge.revise(source))
    path = tmp_path / "task.json"
    path.write_text(
        json.dumps({**payload, "graph_session": "task14-worker-test"}), encoding="utf-8"
    )
    monkeypatch.setattr(upstream_graph_process, "Path", lambda _: path)
    monkeypatch.setattr(
        upstream_graph_process.sys,
        "stdin",
        io.TextIOWrapper(
            io.BytesIO(b'{"sequence":1,"outcome":"candidate_error","detail":"test delivery"}\n'),
            encoding="utf-8",
        ),
    )
    upstream_graph_process.main()
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [event["kind"] for event in events] == ["call", "judgment"]
    assert events[-1]["outcome"] == "candidate_error"
    assert events[-1]["evidence"]["calls"] == 1
