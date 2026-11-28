import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from graybench.native_worker import run_payload

SCRIPT = Path(__file__).resolve().parents[2] / "docs/reliability-evidence/bell_native_diagnostic.py"


def observer():
    assert SCRIPT.is_file(), "Missing profiled native reference observer"
    spec = importlib.util.spec_from_file_location("bell_native_diagnostic", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def payload(code, test, suite="normal"):
    return {
        "protocol": "qhe-native-worker-v1",
        "suite": suite,
        "entry_point": "answer",
        "public_prefix": "",
        "code": code,
        "test": test,
    }


@pytest.mark.parametrize("suite", ["normal", "hard"])
def test_observation_does_not_add_an_entry_point_call(suite):
    item = payload(
        "calls = 0\ndef answer():\n global calls\n calls += 1\n return {'00': calls}",
        "def check(candidate):\n assert candidate() == {'00': 1}\n assert calls == 1\n"
        + ("check(answer)" if suite == "hard" else ""),
        suite,
    )
    result = observer().profiled(item, run_payload)
    assert result["worker_result"] == {"status": "pass", "phase": "test", "completed": True}
    assert result["calls"] == 1
    assert result["returns"] == [{"json": '{"00":1}'}]
    assert sys.getprofile() is None


def test_snapshot_precedes_check_mutation():
    item = payload(
        "def answer():\n return ['00', '11']",
        "def check(candidate):\n result = candidate()\n result.clear()\n assert result == []",
    )
    result = observer().profiled(item, run_payload)
    assert result["returns"] == [{"json": '["00","11"]'}]
    assert result["worker_result"]["status"] == "pass"


@pytest.mark.parametrize(
    "code,test,status,exception",
    [
        (
            "def answer():\n return 0",
            "def check(candidate):\n assert candidate() == 1",
            "fail",
            "AssertionError",
        ),
        (
            "def answer():\n raise ValueError('broken')",
            "def check(candidate):\n candidate()",
            "candidate_error",
            "ValueError",
        ),
        (
            "def answer():\n return {}",
            "def check(candidate):\n candidate()['00']",
            "infrastructure_error",
            "KeyError",
        ),
    ],
)
def test_observer_retains_native_exception_decision(code, test, status, exception):
    item = payload(code, test)
    result = observer().profiled(item, run_payload)
    assert result["worker_result"] == run_payload(item)
    assert result["worker_result"]["status"] == status
    assert result["worker_result"]["exception_type"] == exception
    assert result["calls"] == 1
    assert sys.getprofile() is None


def test_observer_restores_profiler_when_worker_rejects_payload():
    with pytest.raises(ValueError, match="protocol"):
        observer().profiled({}, run_payload)
    assert sys.getprofile() is None


def test_existing_profiler_is_not_silently_overwritten():
    def existing(frame, event, arg):
        return None

    sys.setprofile(existing)
    try:
        with pytest.raises(ValueError, match="profiler"):
            observer().profiled({}, run_payload)
        assert sys.getprofile() is existing
    finally:
        sys.setprofile(None)


def test_capture_failure_does_not_change_native_pass():
    result = observer().profiled(
        payload("def answer():\n return object()", "def check(candidate):\n candidate()"),
        run_payload,
    )
    assert result["worker_result"]["status"] == "pass"
    assert result["calls"] == 1
    assert result["returns"] == [{"capture_error": "TypeError"}]


def test_worker_cli_preserves_original_test_and_exclusive_result(tmp_path):
    worker = Path(__file__).resolve().parents[1] / "src/graybench/native_worker.py"
    output = tmp_path / "result.json"
    item = payload(
        "def answer():\n return ['11']", "def check(candidate):\n assert candidate() == ['11']"
    )
    command = [sys.executable, "-I", str(SCRIPT), "worker", str(worker), str(output)]
    first = subprocess.run(
        command, input=json.dumps(item).encode(), capture_output=True, check=False
    )
    assert first.returncode == 0, first.stderr
    original = output.read_bytes()
    assert json.loads(original)["returns"] == [{"json": '["11"]'}]
    second = subprocess.run(
        command, input=json.dumps(item).encode(), capture_output=True, check=False
    )
    assert second.returncode != 0
    assert output.read_bytes() == original


def test_incomplete_experiment_cannot_verify(tmp_path):
    module = observer()
    plan = {"roster": [{"arm": "native", "repeat": 1, "suite": "normal", "number": 1}]}
    raw = module.encoded(plan)
    (tmp_path / "plan.json").write_bytes(raw)
    (tmp_path / "report.json").write_bytes(
        module.encoded({"plan_sha256": module.digest(raw), "records": []})
    )
    with pytest.raises(ValueError, match="Incomplete"):
        module.verify_files(tmp_path)


def test_launch_failure_is_an_observation_not_a_roster_abort(tmp_path):
    result = observer().execute([str(tmp_path / "missing.exe")], b"{}", tmp_path, 1)
    assert result["execution"] == "launch_error"
    assert result["returncode"] is None
    assert result["launch_error"]["type"] == "FileNotFoundError"


def test_timeout_retains_captured_output(tmp_path):
    result = observer().execute(
        [sys.executable, "-I", "-c", "import time; print('partial', flush=True); time.sleep(5)"],
        b"",
        tmp_path,
        0.5,
    )
    assert result["execution"] == "timeout"
    assert result["returncode"] is None
    assert b"partial" in result["stdout"]


def test_invalid_result_keeps_raw_bytes_verifiable(tmp_path):
    module = observer()
    item = {"arm": "native", "repeat": 1, "suite": "normal", "number": 1}
    name = "00-native-normal-1-r1"
    case = tmp_path / name
    case.mkdir()
    (case / "payload.json").write_bytes(b"{}")
    (case / "result.json").write_bytes(b"{partial")
    files = {
        path.name: {"sha256": module.digest(path.read_bytes()), "bytes": path.stat().st_size}
        for path in case.iterdir()
    }
    record = {**item, "directory": name, "execution": "timeout", "returncode": None, "files": files}
    (case / "process.json").write_bytes(module.encoded(record))
    plan = {"roster": [item], "payloads": [{"suite": "normal", "number": 1, "payload": {}}]}
    raw = module.encoded(plan)
    (tmp_path / "plan.json").write_bytes(raw)
    (tmp_path / "report.json").write_bytes(
        module.encoded({"plan_sha256": module.digest(raw), "records": [record]})
    )
    result = module.verify_files(tmp_path)["results"][0]
    assert result["result"] is None
    assert result["result_error"] == "JSONDecodeError"
    (case / "result.json").write_bytes(b"changed")
    with pytest.raises(ValueError, match="artifact differs"):
        module.verify_files(tmp_path)


def test_experiment_verifies_nested_subprocess_artifacts(tmp_path, monkeypatch):
    module = observer()
    item = {"arm": "native", "repeat": 1, "suite": "normal", "number": 1}
    answer = payload(
        "from pathlib import Path\n"
        "def answer():\n"
        " cache = Path('~/AppData/Local/Entry Points')\n"
        " cache.mkdir(parents=True)\n"
        " (cache / 'plugin-cache').write_bytes(b'entry metadata')\n"
        " return 2",
        "def check(candidate):\n assert candidate() == 2",
    )
    plan = {
        "roster": [item],
        "payloads": [{"suite": "normal", "number": 1, "payload": answer}],
        "runtime": {},
        "timeout_seconds": 10,
    }
    monkeypatch.setattr(module, "make_plan", lambda *_: plan)
    monkeypatch.setattr(module, "inspect_runtime", lambda _: {})
    directory = tmp_path / "experiment"
    module.run_experiment(tmp_path, Path(sys.executable), directory)

    assert module.verify_files(directory)["results"][0]["result"]["status"] == "pass"
    artifact = directory / "00-native-normal-1-r1/~/AppData/Local/Entry Points/plugin-cache"
    assert artifact.read_bytes() == b"entry metadata"
    artifact.write_bytes(b"changed metadata")
    with pytest.raises(ValueError, match="artifact differs"):
        module.verify_files(directory)
