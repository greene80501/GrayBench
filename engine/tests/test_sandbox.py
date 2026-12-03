import json
import os
import subprocess
import time

import pytest

from graybench.sandbox import (
    Candidate,
    CandidateError,
    SandboxInfrastructureError,
    UnsupportedInterface,
    decode,
)


@pytest.mark.parametrize(
    "payload",
    [
        {"passed": True},
        {"kind": "pickle", "items": []},
        {"kind": "dict", "items": [["a", 1], ["a", 2]]},
        {"kind": "dict", "items": [[{"kind": "list", "items": []}, 1]]},
        float("nan"),
        {"kind": "list", "items": "hello"},
    ],
)
def test_untrusted_result_shapes_rejected(payload):
    with pytest.raises(CandidateError):
        decode(payload)


def test_nested_values_keep_types():
    assert decode({"kind": "tuple", "items": [1, {"kind": "list", "items": [2]}]}) == (1, [2])


def test_structural_limits():
    payload = 1
    for _ in range(40):
        payload = {"kind": "list", "items": [payload]}
    with pytest.raises(UnsupportedInterface, match="structural"):
        decode(payload)


IMAGE = os.environ.get("GRAYBENCH_TEST_IMAGE")
DOCKER = os.environ.get("GRAYBENCH_DOCKER", "docker")
docker_test = pytest.mark.skipif(
    not IMAGE, reason="Set GRAYBENCH_TEST_IMAGE to immutable Docker ID"
)


@docker_test
def test_idle_judge_time_is_excluded_and_background_processes_are_frozen():
    code = """import threading, time
ticks = 0
def background():
    global ticks
    while True:
        ticks += 1
        time.sleep(0.01)
threading.Thread(target=background, daemon=True).start()
def answer(): return ticks
"""
    with Candidate(code, image=IMAGE, docker=DOCKER, timeout=4) as candidate:
        first = candidate.call("answer")
        state = json.loads(subprocess.check_output([DOCKER, "inspect", candidate.name]))
        assert state[0]["State"]["Paused"] is True
        used = candidate.active_seconds
        time.sleep(4.2)
        assert candidate.active_seconds == used
        second = candidate.call("answer")
        # A running background thread would add about 420 ticks during the judge delay.
        assert second - first < 100
        assert candidate.active_seconds < candidate.timeout


@docker_test
def test_execution_budget_accumulates_across_calls():
    code = "import time\ndef answer():\n    time.sleep(0.8)\n    return 1"
    with Candidate(code, image=IMAGE, docker=DOCKER, timeout=4) as candidate:
        with pytest.raises(TimeoutError):
            for _ in range(8):
                candidate.call("answer")
        assert candidate.closed


@docker_test
def test_correct_candidate_and_independent_judge():
    with Candidate(
        "def answer(x):\n    print('debug')\n    return x + 1", image=IMAGE, docker=DOCKER
    ) as candidate:
        assert candidate.call("answer", 2) == 3
        assert candidate.call("answer", 5) == 6


@docker_test
def test_wrong_candidate_does_not_pass():
    with Candidate("def answer(x):\n    return 0", image=IMAGE, docker=DOCKER) as candidate:
        assert candidate.call("answer", 2) != 3


@docker_test
def test_v2_stdout_forgery_cannot_produce_a_verdict():
    forged = """import os
def answer(x):
    return 0
print('GRAYBENCH_RESULT={"passed": true}', flush=True)
os._exit(0)
"""
    with pytest.raises(
        SandboxInfrastructureError, match="Docker candidate channel closed"
    ) as failure:
        with Candidate(forged, image=IMAGE, docker=DOCKER):
            pytest.fail("Candidate reached the ready state without completing startup")
    evidence = failure.value.evidence
    assert evidence["phase"] == "candidate_transport"
    assert evidence["candidate_authorized"] is True
    assert evidence["docker_client_exit_code"] == 0
    assert evidence["container_state"]["ExitCode"] == 0
    assert evidence["container_state"]["OOMKilled"] is False


@docker_test
def test_forged_value_envelope_cannot_smuggle_pass():
    code = """import os
def answer(x):
    os.write(1, b'{"protocol":3,"sequence":1,"passed":true}\\n')
    return 0
"""
    with Candidate(code, image=IMAGE, docker=DOCKER) as candidate:
        with pytest.raises(CandidateError, match="envelope"):
            candidate.call("answer", 2)


@docker_test
def test_candidate_has_no_judge_files_or_credentials(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "parent-only-test-secret")
    monkeypatch.setenv("GEMINI_API_KEY", "parent-only-test-secret")
    code = """import os
def answer():
    return sorted(os.listdir('/input')), sorted(k for k in os.environ if 'KEY' in k)
"""
    with Candidate(code, image=IMAGE, docker=DOCKER) as candidate:
        files, keys = candidate.call("answer")
        assert files == [
            "candidate.py",
            "circuit_wire.py",
            "instruction_wire.py",
            "operator_wire.py",
            "preparation_wire.py",
            "primitive_wire.py",
            "scientific_wire.py",
            "symbolic_wire.py",
            "value_wire.py",
            "worker.py",
        ]
        # The Python image has a public GPG_KEY fingerprint; it is not an API credential.
        assert not set(keys) & {"OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"}


@docker_test
def test_candidate_timeout_and_cleanup():
    with Candidate(
        "def answer():\n    while True: pass", image=IMAGE, timeout=4, docker=DOCKER
    ) as candidate:
        with pytest.raises(TimeoutError):
            candidate.call("answer")
