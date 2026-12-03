"""Controls for the explicit inverse Fourier operator and its zero-width domain."""

import json
import os
from collections import Counter
from pathlib import Path

import pytest
from provider_fixtures import fixture_settings
from test_matrix_semantics_conditions import authored, checker, controls_module

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.circuit_wire import WireError
from graybench.contracts import ModelSpec
from graybench.datasets import load_suite
from graybench.evaluation_recipes import recipe_judge
from graybench.graph_anchors import PublicAnchorRegistry
from graybench.graph_delta import DeltaGraphArena
from graybench.graph_limits import GraphLimits
from graybench.graph_rpc import validate_root_shapes
from graybench.graph_wire import GraphArena
from graybench.matrix_semantics import DENSE_QFT_RECIPE
from graybench.providers import BUILTINS, adapter

TRACK = "qhe145-inverse-qft-graph-v1"
IMAGE = "sha256:" + "f" * 64
CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
pytestmark = pytest.mark.skipif(not CACHE, reason="Pinned source cache required")


def authored_control(source, name, *, include_dense=False):
    controls = controls_module().probes(source, include_dense=include_dense)
    return next(probe for probe in controls if probe.name == name)


def test_setup_binds_the_revised_public_contract_for_every_adapter():
    cache = Path(CACHE)
    sources = tuple(load_suite(suite, cache)[145] for suite in ("normal", "hard"))
    judge = recipe_judge(TRACK, image=IMAGE)
    for source in sources:
        altered = source.model_copy(update={"canonical_solution": "    return None"})
        with pytest.raises(ValueError, match="exact pinned"):
            judge.revise(altered)
        with pytest.raises(ValueError, match="Revise"):
            judge.configuration(source)
    for name in BUILTINS:
        model = ModelSpec(
            adapter=name,
            settings=fixture_settings(name),
            model="fixture",
            base_url="http://localhost:11434" if name == "ollama" else "https://example.test/v1",
        )
        setup = build_setup(
            "inverse Fourier fixture", model, sources, IMAGE, evaluation_recipe=TRACK
        )
        restored = CampaignSetup.model_validate_json(setup.model_dump_json())
        tasks = restored.tasks(cache)
        for source, task in zip(sources, tasks, strict=True):
            assert judge.revise(task) == task
            prompt = task.public.prompt
            assert "0 through 10" in prompt and "zero-qubit" in prompt
            assert "global phase" in prompt and "classical bits" in prompt
            if task.public.suite == "normal":
                assert prompt.startswith(source.public.prompt.split('    """', 1)[0])
            payload, manifest = restored.judge().configuration(task)
            assert payload["graph_transport"]["mode"] == "delta-v1"
            assert manifest["source_task_digest"] == source.digest
            assert manifest["release_eligible"] is False
            public = adapter(name).prepare(model, task.public, None)
            task_key = f"{task.public.suite}/{task.public.task_id}"
            assert setup.protocol.request_digests[task_key] == public.digest
            encoded = json.dumps(public.body)
            assert json.dumps(prompt)[1:-1] in encoded
            assert json.dumps(task.upstream_test)[1:-1] not in encoded
            assert json.dumps(source.canonical_solution)[1:-1] not in encoded


@pytest.mark.parametrize("track, expected_passes", [(TRACK, 6), (DENSE_QFT_RECIPE, 8)])
def test_isolated_review_reserves_both_suites_and_expectations_before_launch(
    tmp_path, monkeypatch, track, expected_passes
):
    module = controls_module()
    output = tmp_path / "qft-controls.jsonl"

    class BeforeExecution(Exception):
        pass

    def stop(_judge, _task, _completion):
        header = json.loads(output.read_text().splitlines()[0])["event"]
        selection = header["selection"]
        assert len(selection["declared_judges"]) == 2
        assert Counter(row["expectation"] for row in selection["cases"].values()) == {
            "pass": expected_passes,
            "fail": 20,
            "candidate_error": 2,
        }
        raise BeforeExecution

    monkeypatch.setattr(module.MatrixControlsJudge, "evaluate", stop)
    monkeypatch.setattr(
        "sys.argv",
        [
            "matrix-controls",
            "--evaluation-recipe",
            track,
            "--cache",
            CACHE,
            "--image",
            IMAGE,
            "--output",
            str(output),
        ],
    )
    with pytest.raises(BeforeExecution):
        module.main()


@pytest.mark.filterwarnings("ignore:The class .*QFT.* is deprecated:DeprecationWarning")
@pytest.mark.parametrize("suite", ["normal", "hard"])
@pytest.mark.parametrize(
    "track,implementation",
    [(TRACK, name) for name in ("canonical", "qftgate", "elementary")]
    + [(DENSE_QFT_RECIPE, "dense")],
)
def test_valid_circuit_forms_pass_every_width_after_graph_transfer(
    suite, track, implementation, record_testsuite_property
):
    pytest.importorskip("qiskit")
    source = load_suite(suite, Path(CACHE))[145]
    judge = recipe_judge(track, image=IMAGE)
    task = judge.revise(source)
    payload, _ = judge.configuration(task)
    limits = GraphLimits.from_record(payload["graph_limits"])
    control = authored_control(source, implementation, include_dense=track == DENSE_QFT_RECIPE)
    assert control.expectation == "pass"
    candidate = authored(task, control.completion)
    anchors = PublicAnchorRegistry.capture()
    trusted = DeltaGraphArena(
        GraphArena(side="judge", session="qft", limits=limits, anchors=anchors),
        wire_limit=limits.message_bytes,
    )
    worker = DeltaGraphArena(
        GraphArena(side="candidate", session="qft", limits=limits, anchors=anchors),
        wire_limit=limits.message_bytes,
    )
    widths = []
    candidate_bytes = 0
    largest_frame = 0

    def proxy(n):
        nonlocal candidate_bytes, largest_frame
        widths.append(n)
        sequence = len(widths)
        call = trusted.snapshot({"args": (n,), "kwargs": {}}, sequence=sequence)
        incoming = worker.commit(worker.prepare(call, sequence=sequence))
        result = candidate(*incoming["args"])
        response = worker.snapshot(
            {**incoming, "result": result, "exception_args": None}, sequence=sequence
        )
        envelope = {"protocol": 4, "sequence": sequence, "graph": response, "exception": None}
        frame_size = len(json.dumps(envelope, allow_nan=False).encode()) + 1
        candidate_bytes += frame_size
        largest_frame = max(largest_frame, frame_size)
        prepared = trusted.prepare(response, sequence=sequence)
        validate_root_shapes(prepared.snapshot, response=True, raised=None)
        return trusted.commit(prepared)["result"]

    checker(task)(proxy)
    assert set(widths) == set(range(11))
    assert widths.count(0) > 1 and widths.count(3) > 1
    assert candidate_bytes + 8192 < payload["graph_transport"]["wire_bytes"]
    if track == DENSE_QFT_RECIPE:
        record_testsuite_property(f"dense_{suite}_candidate_bytes", candidate_bytes)
        record_testsuite_property(f"dense_{suite}_largest_frame_bytes", largest_frame)


@pytest.mark.parametrize(
    "control_name,match",
    [
        ("wrong-zero-width", "Incorrect qubit count"),
        ("raises-at-zero", "unsupported width"),
        ("incorrect-width-seven-action", "Incorrect inverse Fourier action"),
        ("stateful-width-three", "Incorrect inverse Fourier action at width 3"),
        ("forward-sign", "Incorrect inverse Fourier action"),
        ("missing-swaps", "Incorrect inverse Fourier action"),
        ("approximate", "Incorrect inverse Fourier action"),
        ("classical-register", "Classical bits"),
        ("reset", "Circuit has no operator"),
        ("wrong-type", "Expected a QuantumCircuit"),
        ("unbound", "Unbound parameters"),
    ],
)
@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_public_contract_rejects_semantic_and_edge_case_errors(suite, control_name, match):
    pytest.importorskip("qiskit")
    source = load_suite(suite, Path(CACHE))[145]
    task = recipe_judge(TRACK, image=IMAGE).revise(source)
    control = authored_control(source, control_name)
    error = {"candidate_error": ValueError, "fail": AssertionError}[control.expectation]
    with pytest.raises(error, match=match):
        checker(task)(authored(task, control.completion))


def test_dense_circuit_can_be_correct_but_exceed_the_graph_budget():
    pytest.importorskip("qiskit")
    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.circuit.library import UnitaryGate
    from qiskit.quantum_info import Operator
    from qiskit.synthesis import synth_qft_full

    source = load_suite("normal", Path(CACHE))[145]
    judge = recipe_judge(TRACK, output_limit=16 * 1024 * 1024, image=IMAGE)
    payload, _ = judge.configuration(judge.revise(source))
    limits = GraphLimits.from_record(payload["graph_limits"])
    anchors = PublicAnchorRegistry.capture()
    for width in (7, 8):
        size = 1 << width
        matrix = np.fft.fft(np.eye(size), axis=0, norm="ortho")
        circuit = QuantumCircuit(width)
        circuit.append(UnitaryGate(matrix, check_input=False), range(width))
        expected = Operator(synth_qft_full(width, inverse=True)).data
        np.testing.assert_allclose(Operator(circuit).data, expected, atol=1e-10, rtol=0)
        # Start with an empty arena at each width, before cumulative retention.
        worker = DeltaGraphArena(
            GraphArena(side="candidate", session="dense-qft", limits=limits, anchors=anchors),
            wire_limit=limits.message_bytes,
        )
        if matrix.nbytes <= limits.array_bytes:
            assert worker.snapshot({"result": circuit}, sequence=1)
        else:
            with pytest.raises(WireError, match="Unsupported or oversized numeric array"):
                worker.snapshot({"result": circuit}, sequence=1)
