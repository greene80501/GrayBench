"""A wider resource profile still uses the exact graph codec and legacy limits."""

import io
import json
import os
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from graybench import graph_worker
from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.circuit_wire import WireError
from graybench.datasets import load_suite
from graybench.graph_anchors import PublicAnchorRegistry
from graybench.graph_delta import DeltaGraphArena
from graybench.graph_limits import GraphLimits, transport_record, validate_transport
from graybench.graph_numeric import geometry
from graybench.graph_wire import GraphArena
from graybench.sandbox import Candidate, CandidateError, CandidateInterfaceError

IMAGE = "sha256:" + "a" * 64
MIB = 1024 * 1024
PROFILE = "dense-circuit-v1"
TRACK = "qhe145-inverse-qft-wide-graph-v2"
EARLIER_TRACK = "qhe145-inverse-qft-graph-v1"


def test_dense_graph_transport_binds_its_profile_to_both_endpoints():
    limits = GraphLimits(
        message_bytes=64 * MIB,
        array_bytes=48 * MIB,
        matrix_bytes=48 * MIB,
        resource_profile=PROFILE,
    )
    assert GraphLimits.from_record(limits.record()) == limits
    assert "resource_profile" not in GraphLimits().record()
    transport = transport_record("delta-v1", 64 * MIB, resource_profile=PROFILE)
    assert validate_transport(transport, limits=limits) == transport
    with pytest.raises(WireError):
        validate_transport(
            {key: value for key, value in transport.items() if key != "resource_profile"}
        )
    with pytest.raises(WireError, match="profile"):
        validate_transport(
            transport_record("delta-v1", MIB),
            limits=GraphLimits(message_bytes=MIB, resource_profile=PROFILE),
        )


def test_wide_numeric_extent_does_not_change_another_arenas_limit():
    np = pytest.importorskip("numpy")
    value = np.arange(65536, dtype=np.complex128)
    legacy = GraphLimits(message_bytes=4 * MIB, array_bytes=2 * MIB)
    dense = GraphLimits(message_bytes=4 * MIB, array_bytes=2 * MIB, resource_profile=PROFILE)
    sender = GraphArena(side="candidate", session="dense", limits=dense)
    receiver = GraphArena(side="judge", session="dense", limits=dense)
    earlier = GraphArena(side="judge", session="dense", limits=legacy)
    snapshot = sender.snapshot({"array": value}, sequence=1)
    actual = receiver.commit(receiver.prepare(snapshot, sequence=1))["array"]
    np.testing.assert_array_equal(actual, value)
    with pytest.raises(WireError, match="logical extent"):
        geometry(snapshot["nodes"][0]["state"])
    with pytest.raises(WireError):
        earlier.prepare(snapshot, sequence=1)
    with pytest.raises(WireError):
        earlier.snapshot({"array": value}, sequence=1)


def test_dense_numeric_profile_keeps_the_object_reference_extent():
    np = pytest.importorskip("numpy")
    limits = GraphLimits(message_bytes=4 * MIB, array_bytes=2 * MIB, resource_profile=PROFILE)
    arena = GraphArena(side="judge", session="dense", limits=limits)
    with pytest.raises(WireError, match="logical extent"):
        arena.snapshot({"slots": np.full(70_000, None, dtype=object)}, sequence=1)


def test_dense_qft_has_the_same_requests_and_distinct_frozen_judge(model):
    root = os.environ.get("GRAYBENCH_TEST_CACHE")
    if root is None:
        pytest.skip("Pinned source cache required")
    cache = Path(root)
    sources = tuple(load_suite(suite, cache)[145] for suite in ("normal", "hard"))
    standard = build_setup("standard", model, sources, IMAGE, evaluation_recipe=EARLIER_TRACK)
    wider = build_setup("dense", model, sources, IMAGE, evaluation_recipe=TRACK)
    assert standard.protocol.request_digests == wider.protocol.request_digests
    assert standard.protocol.judge_digest != wider.protocol.judge_digest
    restored = CampaignSetup.model_validate_json(wider.model_dump_json())
    assert restored.output_limit == 64 * MIB
    with pytest.raises(ValueError, match="requires its frozen output budget"):
        CampaignSetup.model_validate({**wider.model_dump(), "output_limit": 32 * MIB})
    with pytest.raises(ValueError, match="requires the dense QFT recipe"):
        CampaignSetup.model_validate({**standard.model_dump(), "output_limit": 64 * MIB})
    for task in restored.tasks(cache):
        payload, manifest = restored.judge().configuration(task)
        assert payload["graph_limits"]["resource_profile"] == PROFILE
        assert payload["graph_transport"]["resource_profile"] == PROFILE
        assert payload["graph_limits"]["array_bytes"] == 48 * MIB
        assert manifest["release_eligible"] is False


@pytest.mark.parametrize("wide", [False, True])
def test_graph_worker_applies_the_bound_profile_at_runtime(tmp_path, monkeypatch, wide):
    pytest.importorskip("qiskit")
    import numpy as np
    from qiskit.quantum_info import Operator
    from qiskit.synthesis import synth_qft_full

    profile = PROFILE if wide else GraphLimits().resource_profile
    limits = GraphLimits(
        message_bytes=8 * MIB, array_bytes=4 * MIB, matrix_bytes=4 * MIB, resource_profile=profile
    )
    anchors = PublicAnchorRegistry.capture()
    trusted = DeltaGraphArena(
        GraphArena(side="judge", session="dense-worker", limits=limits, anchors=anchors),
        wire_limit=limits.message_bytes,
    )
    config = {
        "session": trusted.session,
        "anchors": anchors.manifest(),
        "limits": limits.record(),
        "transport": transport_record("delta-v1", limits.message_bytes, resource_profile=profile),
    }
    (tmp_path / "graph_config.json").write_text(json.dumps(config), encoding="utf-8")
    (tmp_path / "candidate.py").write_text(
        """import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit.library import UnitaryGate

def answer(n):
    circuit = QuantumCircuit(n)
    matrix = np.fft.fft(np.eye(1 << n), axis=0, norm="ortho")
    circuit.append(UnitaryGate(matrix, check_input=False), range(n))
    return circuit
""",
        encoding="utf-8",
    )
    width = 8
    request = {
        "protocol": 4,
        "session": trusted.session,
        "sequence": 1,
        "entry_point": "answer",
        "graph": trusted.snapshot({"args": (width,), "kwargs": {}}, sequence=1),
        "discard_result": False,
    }
    incoming = io.StringIO('{"protocol": 4, "start": true}\n' + json.dumps(request) + "\n")
    outgoing = io.StringIO()
    monkeypatch.setattr(graph_worker, "Path", lambda value: tmp_path / Path(value).name)
    monkeypatch.setattr(sys, "stdin", incoming)
    monkeypatch.setattr(sys, "stdout", outgoing)
    graph_worker.main()
    raw = outgoing.getvalue()
    assert len(raw.encode()) < limits.message_bytes
    responses = [json.loads(line) for line in raw.splitlines()]
    assert responses[0]["runtime_ready"] is True
    assert responses[1] == {"protocol": 4, "ready": True}
    if not wide:
        assert responses[2]["phase"] == "encoding"
        assert responses[2]["error"] == "WireError"
        return
    actual = trusted.commit(trusted.prepare(responses[2]["graph"], sequence=1))["result"]
    expected = synth_qft_full(width, inverse=True)
    np.testing.assert_allclose(Operator(actual).data, Operator(expected).data, atol=1e-10, rtol=0)


def test_candidate_stdout_reads_large_lines_in_chunks_and_enforces_the_cumulative_budget():
    class CountedRawPipe(io.RawIOBase):
        def __init__(self, data):
            super().__init__()
            self.data = io.BytesIO(data)
            self.reads = 0

        def readable(self):
            return True

        def readinto(self, target):
            self.reads += 1
            return self.data.readinto(target)

    frame = b"x" * (128 * 1024) + b"\n"
    pipe = CountedRawPipe(frame + b"over budget\n" + b"drained\n")
    candidate = Candidate.__new__(Candidate)
    candidate.process = SimpleNamespace(stdout=pipe)
    candidate.limit = len(frame) + 3
    candidate.stopping = threading.Event()
    candidate.wire_exceeded = threading.Event()
    messages = []
    candidate._queue = messages.append
    candidate._read_stdout()
    assert messages[0] == frame
    assert isinstance(messages[1], CandidateInterfaceError)
    assert isinstance(messages[2], CandidateError)
    assert len(messages) == 3
    assert candidate.wire_exceeded.is_set()
    assert pipe.reads < 50
