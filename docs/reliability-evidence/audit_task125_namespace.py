"""Check a test-namespace explanation for the published QHE Hard task 125 errors."""

import argparse
import ast
import json
import re
import subprocess
import tempfile
from collections import Counter
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from audit_published_replication import IMAGE, RELEASE, SOURCE_MANIFEST_SHA256, WORKER_SHA256

from graybench.identity import canonical

TASK = "qiskitHumanEval/125"
ENTRY = "circ_to_gate"
EXPECTED = f"name '{ENTRY}' is not defined"
TEST_CALL = b'execute_source(compile_source(payload["test"], "<pinned-test>", "exec"), namespace)'
SEPARATE_CALL = (
    b'execute_source(compile_source(payload["test"], "<pinned-test>", "exec"), '
    b'{"__name__": "native_test"}, namespace)'
)


def digest(raw):
    return sha256(raw).hexdigest()


def same(actual, expected, label):
    if actual != expected:
        raise ValueError(f"{label} differs")


def pinned(path, expected):
    raw = path.read_bytes()
    same(digest(raw), expected, str(path))
    return raw


def topology(source, worker):
    manifest = json.loads(pinned(source / "manifest.json", SOURCE_MANIFEST_SHA256))
    same(manifest["revision"], RELEASE, "Published revision")
    files = {row["path"]: row["sha256"] for row in manifest["files"]}
    tasks = json.loads(pinned(source / "hard-tasks.json", files["hard-tasks.json"]))
    (task,) = [row for row in tasks if row["task_id"] == TASK]
    same(task["entry_point"], ENTRY, "Task entry point")
    answers = json.loads(pinned(source / "hard-answers.json", files["hard-answers.json"]))["models"]
    original = pinned(worker, WORKER_SHA256)
    same(original.count(TEST_CALL), 1, "Worker test execution call sites")
    split = original.replace(TEST_CALL, SEPARATE_CALL)
    selected = {}
    by_model = {}
    for model, roster in sorted(answers.items()):
        counts = Counter()
        same(len(roster[TASK]), 5, f"{model} task samples")
        for index, row in enumerate(roster[TASK]):
            if row["passed"]:
                counts["published_pass"] += 1
                continue
            if row["logs"].strip() != f"Test execution error: {EXPECTED}":
                counts["other_published_failure"] += 1
                continue
            tree = ast.parse(row["code"])
            if not any(
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == ENTRY
                for node in tree.body
            ):
                counts["reported_missing_without_definition"] += 1
                continue
            counts["reported_missing_with_module_definition"] += 1
            selected[f"{model}/{index}"] = {
                "protocol": "qhe-native-worker-v1",
                "suite": "hard",
                "code": row["code"],
                "public_prefix": "",
                "entry_point": ENTRY,
                "test": task["test"],
                "exception_policy": "test_exception_is_failure_v1",
            }
        by_model[model] = dict(counts)
    plan = {
        "schema": "qhe_task125_namespace_diagnostic_v1",
        "published_revision": RELEASE,
        "published_source_manifest_sha256": SOURCE_MANIFEST_SHA256,
        "docker_image": IMAGE,
        "workers": {"shared": WORKER_SHA256, "split_test_globals": digest(split)},
        "test_sha256": digest(task["test"].encode()),
        "published_task_outcomes_by_model": by_model,
        "payloads_sha256": {key: digest(canonical(value)) for key, value in selected.items()},
        "provider_requests": 0,
        "publication_eligible": False,
    }
    return plan, selected, {"shared": original, "split_test_globals": split}


def run_worker(
    worker, payload, *, image=IMAGE, allow_infrastructure_error=False, record_worker_timeout=False
):
    if re.fullmatch(r"sha256:[0-9a-f]{64}", image) is None:
        raise ValueError("Isolated replay requires an immutable image ID")
    name = "graybench-task125-diagnostic-" + uuid4().hex
    command = [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "-i",
        "--name",
        name,
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "64",
        "--memory",
        "2g",
        "--memory-swap",
        "2g",
        "--cpus",
        "2",
        "--user",
        "65534:65534",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,mode=1777,size=67108864",
        "--mount",
        f"type=bind,source={worker},target=/native_worker.py,readonly",
        "-e",
        "HOME=/tmp",
        "-e",
        "OMP_NUM_THREADS=1",
        "-w",
        "/tmp",
        image,
        "sh",
        "-c",
        "python -u /native_worker.py /tmp/graybench-verdict.json "
        "> /tmp/candidate.stdout 2> /tmp/candidate.stderr && cat /tmp/graybench-verdict.json",
    ]
    try:
        result = subprocess.run(
            command, input=canonical(payload), capture_output=True, timeout=120, check=True
        )
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=20, check=False)
        if record_worker_timeout:
            return {"status": "timeout", "phase": "worker"}
        raise
    if not result.stdout or len(result.stdout) > 16384:
        raise ValueError("Missing or oversized isolated worker result")
    record = json.loads(result.stdout)
    same(record.get("completed"), True, "Worker completion")
    allowed = {"pass", "fail", "candidate_error"}
    if allow_infrastructure_error:
        allowed.add("infrastructure_error")
    if record.get("status") not in allowed:
        raise ValueError("Isolated worker returned an unresolved outcome")
    return record


def write(path, data):
    with path.open("xb") as stream:
        stream.write(canonical(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "run", "verify"))
    parser.add_argument("source", type=Path)
    parser.add_argument("worker", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--plan-sha256")
    args = parser.parse_args()
    plan, payloads, workers = topology(args.source, args.worker)
    plan_sha = digest(canonical(plan))
    out = args.output
    if args.mode == "plan":
        write(out / "plan.json", plan)
        print(plan_sha)
        return
    same(args.plan_sha256, plan_sha, "Plan hash")
    same((out / "plan.json").read_bytes(), canonical(plan), "Frozen plan bytes")
    if args.mode == "run":
        if (out / "report.json").exists() or any(out.glob("case-*.json")):
            raise ValueError("Use a fresh planned directory to run this diagnostic")
        with tempfile.TemporaryDirectory(prefix="gb-task125-workers-") as directory:
            sandbox = Path(directory)
            sandbox.chmod(0o755)
            for arm, raw in workers.items():
                path = sandbox / f"{arm}.py"
                path.write_bytes(raw)
                path.chmod(0o444)
            for key, payload in payloads.items():
                case, sample = key.split("/")
                case_id = re.sub(r"[^A-Za-z0-9._-]", "_", case) + "-" + sample
                path = out / f"case-{case_id}.json"
                record = {
                    "case": key,
                    "payload_sha256": plan["payloads_sha256"][key],
                    "workers": plan["workers"],
                    "observed": {
                        arm: run_worker(sandbox / f"{arm}.py", payload) for arm in workers
                    },
                }
                write(path, record)
    rows = [
        json.loads(path.read_bytes())
        for path in sorted(out.glob("case-*.json"), key=lambda path: path.name)
    ]
    same(len(rows), len(payloads), "Isolated case count")
    same({row["case"]: row["payload_sha256"] for row in rows}, plan["payloads_sha256"], "Payloads")
    table = Counter()
    by_model = {}
    for row in rows:
        same(row["workers"], plan["workers"], "Worker identities")
        observed = row["observed"]
        shared = observed["shared"]["status"]
        split = observed["split_test_globals"]
        repro = (
            split["phase"] == "test"
            and split.get("exception_type") == "NameError"
            and split.get("detail") == EXPECTED
        )
        label = f"shared_{shared}/split_{'same_name_error' if repro else split['status']}"
        table[label] += 1
        by_model.setdefault(row["case"].split("/")[0], Counter())[label] += 1
    report = {
        **{key: value for key, value in plan.items() if key != "payloads_sha256"},
        "plan_sha256": plan_sha,
        "judged_pairs_sha256": digest(canonical(rows)),
        "cases": len(rows),
        "selected_models": len(by_model),
        "isolated_outcomes": dict(table),
        "isolated_outcomes_by_model": by_model,
        "historical_namespace_proven": False,
    }
    if args.mode == "run":
        write(out / "report.json", report)
    else:
        same((out / "report.json").read_bytes(), canonical(report), "Verified outcome report")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
