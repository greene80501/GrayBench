"""Verify ordered shots at the worker boundary and in a persisted judgment."""

import copy
import io
import os
import subprocess
from pathlib import Path

import pytest

from graybench.campaign_setup import build_setup
from graybench.contracts import Generation
from graybench.datasets import load_suite
from graybench.evaluation_campaign import JudgmentRunner
from graybench.evaluation_recipes import recipe_judge
from graybench.identity import canonical, identity
from graybench.providers import Ollama
from graybench.task14_revision import CAPTURED_TRACK, TRACK
from graybench.trusted_observation import BELL_SHOTS
from graybench.upstream_evidence import CAPTURE, capture_judgment, verify_review_judgment

CACHE = os.environ.get("GRAYBENCH_TEST_CACHE")
SAMPLER = os.environ.get("GRAYBENCH_TEST_SAMPLER_PYTHON")
IMAGE = "sha256:" + "a" * 64
SAMPLES = ["11", "00", "00", "11"] * 25
CALL = {"kind": "call", "sequence": 1, "graph": {}}
RESPONSE = {
    "sequence": 1,
    "outcome": "returned",
    "response": {"protocol": 4, "sequence": 1, "graph": {}, "exception": None},
}


def terminal(outcome, evidence):
    return canonical({"kind": "judgment", "outcome": outcome, "evidence": evidence}) + b"\n"


def saved(outcome, evidence, policy=BELL_SHOTS):
    message, artifact = capture_judgment(terminal(outcome, evidence), limit=4096)
    return {
        **evidence,
        "manifest": {
            "trusted_judgment_capture": CAPTURE,
            "output_limit": 4096,
            **({"trusted_observation_policy": policy} if policy is not None else {}),
        },
        "termination_source": "trusted_judgment",
        "trusted_judgment": message,
        "trusted_judgment_artifact": artifact,
        "transcript": [
            {
                "call": identity(CALL),
                "response": identity(RESPONSE),
                "call_data": copy.deepcopy(CALL),
                "response_data": copy.deepcopy(RESPONSE),
            }
        ],
    }


def observation(samples):
    return {"schema": BELL_SHOTS, "samples": list(samples)}


def judge_mount(args):
    mount = args[args.index("--mount") + 1]
    return Path(mount.removeprefix("type=bind,source=").removesuffix(",target=/judge,readonly"))


def save_answer(ledger, model, setup, task, answer):
    run = ledger.create_run(setup.protocol)
    sample = ledger.samples(run)[0]["id"]
    attempt = ledger.begin_attempt(sample, Ollama().prepare(model, task.public, None))
    ledger.finish_attempt(
        attempt,
        "returned",
        {},
        200,
        Generation(
            text=answer,
            returned_model=model.model,
            response_id=None,
            finish_reason="stop",
            usage={},
        ),
    )
    return run


def saved_inner(ledger):
    bound = ledger.blob(ledger.db.execute("SELECT evidence FROM judgments").fetchone()[0])
    return bound["judgment"]["inner"]


@pytest.mark.parametrize("samples", [SAMPLES, ["00"] * 100, ["11"] * 100])
def test_verified_shots_keep_their_original_order_and_allow_ideal_tails(samples):
    evidence = saved("pass", {"calls": 1, "trusted_observation": observation(samples)})
    verify_review_judgment("pass", evidence)
    evidence = copy.deepcopy(evidence)
    evidence["trusted_observation"]["samples"][0] = "00" if samples[0] == "11" else "11"
    with pytest.raises(ValueError, match="trusted judgment"):
        verify_review_judgment("pass", evidence)


@pytest.mark.parametrize(
    "outcome, changes, policy",
    [
        ("pass", {}, BELL_SHOTS),
        ("pass", {"trusted_observation": observation(SAMPLES[:-1])}, BELL_SHOTS),
        ("pass", {"trusted_observation": observation(SAMPLES[:-1] + ["01"])}, BELL_SHOTS),
        ("pass", {"trusted_observation": observation(SAMPLES), "calls": True}, BELL_SHOTS),
        ("pass", {"trusted_observation": observation(SAMPLES), "calls": 2}, BELL_SHOTS),
        ("fail", {"trusted_observation": observation(SAMPLES)}, BELL_SHOTS),
        ("pass", {"trusted_observation": observation(SAMPLES)}, None),
    ],
)
def test_byte_consistent_but_invalid_observations_do_not_verify(outcome, changes, policy):
    evidence = saved(outcome, {"calls": 1, **changes}, policy)
    with pytest.raises(ValueError, match="observation"):
        verify_review_judgment(outcome, evidence)


def test_failed_and_historical_judgments_do_not_require_shots():
    verify_review_judgment("fail", saved("fail", {"calls": 1}))
    verify_review_judgment("pass", saved("pass", {"calls": 1}, None))


@pytest.mark.parametrize(
    "change", ["missing", "duplicate", "response_digest", "candidate_exception", "reply_sequence"]
)
def test_valid_shots_require_one_matching_recorded_call(change):
    evidence = saved("pass", {"calls": 1, "trusted_observation": observation(SAMPLES)})
    if change == "missing":
        evidence.pop("transcript")
    elif change == "duplicate":
        evidence["transcript"] *= 2
    elif change == "response_digest":
        evidence["transcript"][0]["response"] = "f" * 64
    else:
        reply = evidence["transcript"][0]["response_data"]
        if change == "candidate_exception":
            reply["response"]["exception"] = "ValueError"
        else:
            reply["response"]["sequence"] = 2
        evidence["transcript"][0]["response"] = identity(reply)
    with pytest.raises(ValueError, match="trusted observation"):
        verify_review_judgment("pass", evidence)


def test_rejected_terminal_bytes_remain_checked_and_unscored():
    incomplete = saved("pass", {"calls": 1})
    evidence = {
        "manifest": incomplete["manifest"],
        "termination_source": "host_error",
        "rejected_trusted_judgment_artifact": incomplete["trusted_judgment_artifact"],
        "transcript": incomplete["transcript"],
    }
    verify_review_judgment("infrastructure_error", evidence)
    corrupt = copy.deepcopy(evidence)
    corrupt["rejected_trusted_judgment_artifact"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="Rejected trusted judgment"):
        verify_review_judgment("infrastructure_error", corrupt)
    good = saved("pass", {"calls": 1, "trusted_observation": observation(SAMPLES)})
    evidence["rejected_trusted_judgment_artifact"] = good["trusted_judgment_artifact"]
    with pytest.raises(ValueError, match="Rejected trusted judgment"):
        verify_review_judgment("infrastructure_error", evidence)


@pytest.mark.skipif(not CACHE, reason="Needs pinned suites")
@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_recipe_freezes_capture_without_changing_the_public_task_or_check(suite):
    source = load_suite(suite, Path(CACHE))[14]
    v1 = recipe_judge(TRACK, image=IMAGE)
    v2 = recipe_judge(CAPTURED_TRACK, image=IMAGE)
    task = v2.revise(source)
    assert task == v1.revise(source)
    payload1, manifest1 = v1.configuration(task)
    payload2, manifest2 = v2.configuration(task)
    assert payload2 == {**payload1, "trusted_observation_policy": BELL_SHOTS}
    assert manifest2["inner"]["trusted_observation_policy"] == BELL_SHOTS
    assert identity(manifest1) != identity(manifest2)


@pytest.mark.skipif(not CACHE, reason="Needs pinned suites")
@pytest.mark.parametrize("include_shots", [True, False])
@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_lone_terminal_cannot_pass_and_rejected_bytes_are_kept(
    ledger, model, monkeypatch, include_shots
):
    source = load_suite("hard", Path(CACHE))[14]
    setup = build_setup("ordered shots", model, (source,), IMAGE, evaluation_recipe=CAPTURED_TRACK)
    tasks = setup.tasks(Path(CACHE))
    task = tasks[0]
    events = {"calls": 1}
    if include_shots:
        events["trusted_observation"] = observation(SAMPLES)
    raw = terminal("pass", events)
    staged, launched, cleaned = [], [], []

    class LocalTerminal:
        stdin = io.BytesIO()
        stdout = io.BytesIO(raw)
        stderr = io.BytesIO()

        def poll(self):
            return 0

        def wait(self, **_):
            return 0

    def launch(args, **_):
        root = judge_mount(args)
        staged.append((root / "graybench/trusted_observation.py").read_bytes())
        launched.append(args[args.index("--name") + 1])
        return LocalTerminal()

    monkeypatch.setattr("graybench.upstream.subprocess.Popen", launch)
    monkeypatch.setattr("graybench.upstream.subprocess.run", lambda args, **_: cleaned.append(args))
    run = save_answer(ledger, model, setup, task, task.canonical_solution)
    result = JudgmentRunner(ledger, run, tasks, setup.judge()).step()
    assert len(staged) == 1
    assert len(launched) == 1 and launched[0].startswith("graybench-upstream-")
    assert cleaned == [["docker", "rm", "--force", launched[0]]]
    report = ledger.summary(run)
    ledger.verify()
    inner = saved_inner(ledger)
    assert result["outcome"] == "infrastructure_error"
    assert report["pass_at_1"] is None
    assert "trusted_observation" not in inner
    assert inner["rejected_trusted_judgment_artifact"]["text"].encode() == raw


@pytest.mark.skipif(not CACHE or not SAMPLER, reason="Needs pinned suites and sampler")
@pytest.mark.parametrize("suite", ["normal", "hard"])
@pytest.mark.parametrize("wrong_phase", [False, True])
@pytest.mark.usefixtures("fixture_docker_endpoint")
def test_staged_worker_aer_shots_flow_through_the_graph_host_and_ledger(
    suite, wrong_phase, ledger, model, monkeypatch
):
    from qiskit import QuantumCircuit

    from graybench.graph_anchors import PublicAnchorRegistry
    from graybench.graph_delta import DeltaGraphArena
    from graybench.graph_wire import GraphArena

    source = load_suite(suite, Path(CACHE))[14]
    setup = build_setup(
        "staged ordered shots", model, (source,), IMAGE, evaluation_recipe=CAPTURED_TRACK
    )
    tasks = setup.tasks(Path(CACHE))
    task = tasks[0]
    answer = task.canonical_solution
    if wrong_phase:
        answer = answer.replace("    return", "    circuit.z(1)\n    return")

    # Run the real staged judge locally, with the Docker path mapped to its
    # staging directory. The candidate side below submits only authored data.
    script = """
import importlib.util, sys
from pathlib import Path
mount = Path(sys.argv[1])
sys.path.insert(0, str(mount))
spec = importlib.util.spec_from_file_location('staged_worker', mount / 'upstream_process.py')
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)
worker.Path = lambda path: mount / Path(path).name
worker.main()
"""
    start = subprocess.Popen

    def launch(args, **kwargs):
        mount = judge_mount(args)
        env = {
            name: value
            for name, value in os.environ.items()
            if name.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "SYSTEMDRIVE"}
        }
        env["OMP_NUM_THREADS"] = "1"
        # Replace the Docker CLI environment with the local worker's allowlist.
        kwargs.update(env=env, cwd=mount)
        return start([SAMPLER, "-I", "-B", "-c", script, str(mount)], **kwargs)

    class AuthoredCandidate:
        active_seconds = 0
        bootstrap_seconds = 0

        def __init__(self, _code, *, graph_session, graph_limits, **_):
            self.codec = DeltaGraphArena(
                GraphArena(
                    side="candidate",
                    session=graph_session,
                    limits=graph_limits,
                    anchors=PublicAnchorRegistry.capture(),
                ),
                wire_limit=graph_limits.message_bytes,
            )

        def call_graph(self, entry_point, graph, *, batch):
            assert entry_point == "bell_each_shot" and not batch
            roots = self.codec.commit(self.codec.prepare(graph, sequence=1))
            circuit = QuantumCircuit(2)
            circuit.h(0)
            circuit.cx(0, 1)
            if wrong_phase:
                circuit.z(1)
            result = {"circuit": circuit, "shots": 100, "optimization_level": 1}
            response = self.codec.snapshot(
                {**roots, "exception_args": None, "result": result}, sequence=1
            )
            return {"protocol": 4, "sequence": 1, "graph": response, "exception": None}

        def close(self):
            pass

    monkeypatch.setattr("graybench.upstream.subprocess.Popen", launch)
    monkeypatch.setattr("graybench.upstream.subprocess.run", lambda *_, **__: None)
    monkeypatch.setattr("graybench.upstream.Candidate", AuthoredCandidate)
    run = save_answer(ledger, model, setup, task, answer)
    result = JudgmentRunner(ledger, run, tasks, setup.judge()).step()
    assert result["outcome"] == ("fail" if wrong_phase else "pass"), saved_inner(ledger)
    inner = saved_inner(ledger)
    assert len(inner["transcript"]) == 1
    assert inner["trusted_judgment"]["evidence"]["calls"] == 1
    if wrong_phase:
        assert "trusted_observation" not in inner
        assert "Incorrect phi-plus Bell state" in inner["detail"]
    else:
        captured = inner["trusted_observation"]
        assert captured["schema"] == BELL_SHOTS and len(captured["samples"]) == 100
        assert set(captured["samples"]) <= {"00", "11"}
        assert inner["trusted_judgment"]["evidence"]["trusted_observation"] == captured
    ledger.verify()
    assert ledger.summary(run)["complete"]
