"""Recheck saved Gemini Normal passes with the pinned IBM Runtime removal image."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("mode", choices=("plan", "run", "verify"))
parser.add_argument("archive", type=Path)
parser.add_argument("worker", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()

from audit_published_replication import (
    Evidence, IMAGE, RELEASE, SOURCE_MANIFEST_SHA256, WORKER_SHA256,
    dataset, matched_replay, require, runtime_intervention,
)
from audit_qhe_published_test_logs import read_published
from audit_task125_namespace import run_worker
from graybench.identity import canonical, identity

MISSING_RUNTIME = "sha256:b0b93c2919e09615e32cf09983e5042476147a4b759f8ab8325049a7721cf207"
PUBLISHED_ERROR = "Runtime error: No module named 'qiskit_ibm_runtime'"
RESULT_NAME = "gemini-normal-ibm-runtime-replay.json"

def save(path, obj):
    raw = canonical(obj)
    if path.exists():
        require(path.read_bytes() == raw, f"Existing frozen evidence differs: {path.name}")
    else:
        with path.open("xb") as stream:
            stream.write(raw)

evidence = Evidence(args.archive)
manifest = evidence.json("source/manifest.json")
require(manifest["revision"] == RELEASE and
        evidence.hashes["source/manifest.json"] == SOURCE_MANIFEST_SHA256, "Published manifest differs")
files = {f"source/{item['path']}": item["sha256"] for item in manifest["files"]}
for name in ("normal-tasks.json", "normal-answers.json", "gemini-3.6-flash-normal-flags.json"):
    read_published(evidence, files, f"source/{name}")
tasks = dataset(evidence, "normal")
comparison, gained = matched_replay(evidence, "normal", tasks, "gemini")
require(len(gained) == 80 and all(answer["logs"] == PUBLISHED_ERROR for _, answer in gained.values()),
        "Published nonpass error signatures differ")
require(sha256(args.worker.read_bytes()).hexdigest() == WORKER_SHA256, "Native worker differs")
payloads = {}
for key, (original, answer) in gained.items():
    task_id, _ = key
    task = tasks[task_id]
    payload = {
        "protocol": "qhe-native-worker-v1", "suite": "normal", "code": answer["code"],
        "public_prefix": "", "entry_point": task["entry_point"], "test": task["test"],
        "exception_policy": "test_exception_is_failure_v1",
    }
    require(identity(payload) == original["payload_sha256"], f"Native payload differs for {key}")
    payloads[key] = payload
plan = {
    "suite": "normal", "published_revision": RELEASE, "inputs_sha256": identity(evidence.hashes),
    "worker_sha256": WORKER_SHA256, "baseline_image": IMAGE, "without_runtime_image": MISSING_RUNTIME,
    "payloads": [{"task_id": key[0], "sample": key[1], "sha256": identity(payload)}
                 for key, payload in payloads.items()],
}
plan_path = args.output / "plan.json"
if args.mode == "plan":
    args.output.mkdir()
    save(plan_path, plan)
    print(f"Frozen Normal runtime intervention for {len(payloads)} saved answers.", flush=True)
    sys.exit()
require(plan_path.read_bytes() == canonical(plan), "Run plan differs")

def path_for(key):
    task, sample = key
    number = int(task.rsplit("/", 1)[-1])
    return args.output / f"case-{number:03d}-{sample}.json"

if args.mode == "run":
    with tempfile.TemporaryDirectory(prefix="graybench-normal-dependency-") as folder:
        area = Path(folder)
        area.chmod(0o755)
        worker = area / "native-worker.py"
        shutil.copyfile(args.worker, worker)
        worker.chmod(0o444)
        for index, (key, payload) in enumerate(payloads.items(), 1):
            path = path_for(key)
            if path.exists():
                continue
            baseline, _ = gained[key]
            result = run_worker(worker, payload, image=MISSING_RUNTIME, record_worker_timeout=True)
            save(path, {
                "task_id": key[0], "sample": key[1], "pinned_image": IMAGE,
                "without_runtime_image": MISSING_RUNTIME, "with_runtime": baseline["status"],
                "without_runtime": {
                    **result, **{field: baseline[field] for field in
                                 ("completion_sha256", "test_sha256", "payload_sha256")}
                },
            })
            if index % 20 == 0:
                print(f"{index} of {len(payloads)} isolated interventions recorded.", flush=True)

rows = [json.loads(path_for(key).read_bytes()) for key in payloads]
require({path.name for path in args.output.glob("case-*.json")} ==
        {path_for(key).name for key in payloads}, "Unexpected case file")
require(all(row["without_runtime_image"] == MISSING_RUNTIME for row in rows), "Intervention image differs")
require(all(row["without_runtime"]["detail"] == PUBLISHED_ERROR.removeprefix("Runtime error: ")
            for row in rows), "Observed error text differs from the published error")
result_evidence = Evidence(args.output)
if args.mode == "run":
    save(args.output / RESULT_NAME, {"cases": rows})
require(result_evidence.json(RESULT_NAME) == {"cases": rows}, "Combined receipts differ")
outcomes = runtime_intervention(result_evidence, gained, receipt_name=RESULT_NAME)
summary = {
    "schema": "graybench_qhe_normal_runtime_replay_v1", "model": "gemini-3.6-flash",
    "published_source_manifest_sha256": SOURCE_MANIFEST_SHA256,
    "plan_sha256": sha256(plan_path.read_bytes()).hexdigest(),
    "paired_verdicts": comparison["paired_verdicts"],
    "published_only_by_test_phase": comparison["published_only_by_replay_phase"],
    "without_runtime_phase_counts": dict(Counter(row["without_runtime"]["phase"] for row in rows)),
    "intervention": outcomes, "result_sha256": result_evidence.hashes[RESULT_NAME],
    "provider_requests": 0, "historical_environment_proven": False,
}
if args.mode == "run":
    save(args.output / "summary.json", summary)
require((args.output / "summary.json").read_bytes() == canonical(summary), "Combined summary differs")
print(json.dumps(summary, sort_keys=True), flush=True)
