"""A wider resource profile still uses the exact graph codec and legacy limits."""

import base64
import io
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from graybench import graph_worker
from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.candidate_exit import STDERR_TAIL_BYTES, verify_exit
from graybench.circuit_wire import WireError
from graybench.datasets import load_suite
from graybench.graph_anchors import PublicAnchorRegistry
from graybench.graph_delta import DeltaGraphArena
from graybench.graph_limits import GraphLimits, transport_record, validate_transport
from graybench.graph_numeric import geometry
from graybench.graph_wire import GraphArena
from graybench.sandbox import (
    _STREAM_CLOSED,
    Candidate,
    CandidateError,
    CandidateInterfaceError,
    SandboxInfrastructureError,
)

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
    assert messages[2] is _STREAM_CLOSED
    assert len(messages) == 3
    assert candidate.wire_exceeded.is_set()
    assert pipe.reads < 50


def test_candidate_stdout_routes_truncated_frame_to_closed_channel():
    candidate = Candidate.__new__(Candidate)
    candidate.process = SimpleNamespace(stdout=io.BytesIO(b'{"protocol": 4'))
    candidate.limit = 1024
    candidate.stopping = threading.Event()
    candidate.wire_exceeded = threading.Event()
    messages = []
    candidate._queue = messages.append

    candidate._read_stdout()

    assert messages == [_STREAM_CLOSED]


def test_candidate_retries_short_request_writes():
    data = bytearray()

    def write(chunk):
        written = min(3, len(chunk))
        data.extend(chunk[:written])
        return written

    candidate = Candidate.__new__(Candidate)
    candidate.protocol = 3
    candidate.sequence = 1
    candidate.readers = []
    candidate.deadline = time.monotonic() + 2
    candidate.process = SimpleNamespace(stdin=SimpleNamespace(write=write, flush=lambda: None))
    candidate._receive = lambda: {
        "protocol": 3,
        "sequence": 1,
        "value": None,
        "args_after": {},
        "kwargs_after": {},
    }
    frame = b'{"sequence": 1}\n'

    candidate._exchange(frame)

    assert data == frame


def test_candidate_cleanup_still_reaps_and_cleans_after_poll_error():
    def failed_poll():
        raise OSError("Lost local process handle")

    def timed_out_wait(timeout):
        raise subprocess.TimeoutExpired("fixture", timeout)

    services = []
    candidate = Candidate.__new__(Candidate)
    candidate.closed = False
    candidate.stopping = threading.Event()
    candidate.name = candidate.workspace = "test-candidate"
    candidate.workspace_created = True
    candidate.active_started = None
    candidate.process = SimpleNamespace(poll=failed_poll, wait=timed_out_wait)
    candidate.control = SimpleNamespace(
        remove_container=lambda _name: services.append("container"),
        remove_workspace=lambda _name: services.append("workspace"),
        close=lambda: services.append("control"),
    )
    candidate.directory = SimpleNamespace(cleanup=lambda: services.append("temporary_directory"))

    with pytest.raises(SandboxInfrastructureError) as exc:
        candidate.close()

    assert services == ["container", "workspace", "control", "temporary_directory"]
    assert exc.value.evidence["cleanup_errors"]["docker_client_reap"] == "TimeoutExpired"


@pytest.mark.parametrize(
    ("channel", "client_exit", "container_exit", "oom_killed", "expected"),
    [
        ("response", 1, 1, False, CandidateError),
        ("response", 0, 0, False, SandboxInfrastructureError),
        ("request", 1, 1, False, SandboxInfrastructureError),
        ("response", 1, 2, False, SandboxInfrastructureError),
        ("response", 125, 125, False, SandboxInfrastructureError),
        ("response", 137, 137, False, SandboxInfrastructureError),
        ("response", 137, 137, True, CandidateError),
    ],
)
def test_closed_channel_checks_the_daemons_exit_state(
    channel, client_exit, container_exit, oom_killed, expected
):
    state = {
        "Status": "exited",
        "Running": False,
        "Paused": False,
        "ExitCode": container_exit,
        "Error": "",
        "OOMKilled": oom_killed,
    }
    candidate = Candidate.__new__(Candidate)
    candidate.name = "test-candidate"
    candidate.candidate_authorized = True
    candidate.candidate_ready = True
    candidate.stderr = bytearray(b"a" * STDERR_TAIL_BYTES + b"last")
    candidate.stderr_finished = threading.Event()
    candidate.stderr_finished.set()
    candidate.exceeded = threading.Event()
    candidate.process = SimpleNamespace(wait=lambda timeout: client_exit)
    candidate.control = SimpleNamespace(
        client=SimpleNamespace(inspect_container=lambda name: {"State": state})
    )

    error = candidate._closed_channel(channel)
    assert type(error) is expected
    if expected is CandidateError:
        diagnostic = error.exit_diagnostic
        assert diagnostic["stage"] == "call"
        assert diagnostic["docker_exit_code"] == client_exit
        assert diagnostic["container_exit_code"] == container_exit
        assert diagnostic["oom_killed"] is oom_killed
        stderr = diagnostic["stderr"]
        assert stderr["buffered_bytes"] == STDERR_TAIL_BYTES + 4
        assert base64.b64decode(stderr["tail_base64"]) == bytes(
            candidate.stderr[-STDERR_TAIL_BYTES:]
        )
        verify_exit(diagnostic, str(error), output_limit=1024 * 1024)
