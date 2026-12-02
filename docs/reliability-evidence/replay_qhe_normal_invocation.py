"""Test the effect of omitting the explicit check on saved Qiskit HumanEval Normal answers."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("mode", choices=("plan", "run", "verify"))
parser.add_argument("archive", type=Path)
parser.add_argument("worker", type=Path)
parser.add_argument("output", type=Path)
parser.add_argument("--archive-model", choices=("gemini", "gemma"), default="gemini")
parser.add_argument("--joint-only", action="store_true")
args = parser.parse_args()

from audit_published_replication import (
    ARCHIVES, Evidence, IMAGE, OFFLINE_IDS, RELEASE, SOURCE_MANIFEST_SHA256, WORKER_SHA256,
    contrast, dataset, matched_replay, require, task_id,
)
from audit_qhe_published_test_logs import read_published, recorded_category
from audit_task125_namespace import run_worker
from graybench.identity import canonical, identity

MISSING_RUNTIME = "sha256:b0b93c2919e09615e32cf09983e5042476147a4b759f8ab8325049a7721cf207"
CALL = b'        if payload["suite"] == "normal":\n            namespace["check"](candidate)\n'
OMIT = b'        # Diagnostic: the checker is defined but left uncalled.\n'
IMAGES = {"invocation_only": IMAGE, "joint": MISSING_RUNTIME}

def hash_bytes(raw):
    return sha256(raw).hexdigest()

def save(path, record):
    raw = canonical(record)
    if path.exists():
        require(path.read_bytes() == raw, f"Existing evidence differs: {path.name}")
    else:
        with path.open("xb") as stream:
            stream.write(raw)

evidence = Evidence(args.archive)
manifest = evidence.json("source/manifest.json")
require(evidence.hashes["source/manifest.json"] == SOURCE_MANIFEST_SHA256
        and manifest["revision"] == RELEASE, "Published source manifest differs")
files = {f"source/{item['path']}": item["sha256"] for item in manifest["files"]}
display, slug = ARCHIVES[args.archive_model]
for name in ("normal-tasks.json", "normal-answers.json", f"{slug}-normal-flags.json"):
    read_published(evidence, files, f"source/{name}")
tasks = dataset(evidence, "normal")
baseline, _ = matched_replay(evidence, "normal", tasks, args.archive_model)
answers = evidence.json("source/normal-answers.json")["models"][display]
worker = args.worker.read_bytes()
require(hash_bytes(worker) == WORKER_SHA256 and worker.count(CALL) == 1, "Worker anchor differs")
load_only = worker.replace(CALL, OMIT, 1)
compile(load_only, "<load-only-worker>", "exec")

records, payloads = {}, {}
for number in sorted(OFFLINE_IDS):
    key = task_id(number)
    for sample, answer in enumerate(answers[key]):
        stem = f"normal-{number:03d}-{sample}"
        before = evidence.json(f"archived/{args.archive_model}/verdicts/{stem}.json")
        payload = {
            "protocol": "qhe-native-worker-v1", "suite": "normal", "code": answer["code"],
            "public_prefix": "", "entry_point": tasks[key]["entry_point"], "test": tasks[key]["test"],
            "exception_policy": "test_exception_is_failure_v1",
        }
        digest = identity(payload)
        require(digest == before["payload_sha256"] and before["historical_pass"] == answer["passed"],
                f"Archived record differs: {stem}")
        arms = ["joint"]
        if answer["passed"] and before["status"] != "pass":
            require(before["phase"] == "test", f"Unexpected failure phase: {stem}")
            if not args.joint_only:
                arms.append("invocation_only")
        records[stem] = {
            "payload_sha256": digest, "original_status": before["status"],
            "published_pass": answer["passed"], "published_category": recorded_category(answer),
            "arms": arms,
        }
        payloads[stem] = payload

call_count = sum(len(record["arms"]) for record in records.values())
expected_count = len(records) + (0 if args.joint_only else baseline["paired_verdicts"]["published_only"])
require(len(records) == 715 and call_count == expected_count,
        "Frozen case counts differ")
plan = {
    "suite": "normal", "model": slug, "published_revision": RELEASE,
    "source_manifest_sha256": SOURCE_MANIFEST_SHA256, "input_receipts_sha256": identity(evidence.hashes),
    "images": IMAGES, "original_worker_sha256": WORKER_SHA256,
    "load_only_worker_sha256": hash_bytes(load_only), "records": records, "provider_calls": 0,
}
frozen = args.output / "plan.json"
if args.mode == "plan":
    args.output.mkdir()
    (args.output / "cases").mkdir()
    save(frozen, plan)
    print(f"Frozen {len(records)} Normal payloads and {call_count} isolated worker calls.", flush=True)
    sys.exit()
require(frozen.read_bytes() == canonical(plan), "Frozen plan differs")

def read_case(stem, arm):
    path = args.output / "cases" / f"{stem}-{arm}.json"
    item = json.loads(path.read_bytes())
    require(item["case"] == stem and item["arm"] == arm and item["image"] == IMAGES[arm]
            and item["payload_sha256"] == records[stem]["payload_sha256"]
            and item["worker_sha256"] == plan["load_only_worker_sha256"],
            f"Identity differs: {path.name}")
    require(item["observed"]["status"] in {"pass", "fail", "candidate_error", "timeout"},
            f"Unrecognized outcome: {path.name}")
    return item["observed"]

if args.mode == "run":
    with tempfile.TemporaryDirectory(prefix="gb-normal-invocation-") as directory:
        root = Path(directory)
        root.chmod(0o755)
        path = root / "load-only.py"
        path.write_bytes(load_only)
        path.chmod(0o444)
        for index, (stem, case) in enumerate(records.items(), 1):
            for arm in case["arms"]:
                dest = args.output / "cases" / f"{stem}-{arm}.json"
                if dest.exists():
                    read_case(stem, arm)
                    continue
                observed = run_worker(path, payloads[stem], image=IMAGES[arm], record_worker_timeout=True)
                save(dest, {
                    "case": stem, "arm": arm, "image": IMAGES[arm], "observed": observed,
                    "payload_sha256": case["payload_sha256"], "worker_sha256": plan["load_only_worker_sha256"],
                })
            if index % 150 == 0:
                print(f"{index}/{len(records)} fixed payloads judged.", flush=True)

expected = {f"{stem}-{arm}.json" for stem, case in records.items() for arm in case["arms"]}
require({path.name for path in (args.output / "cases").iterdir()} == expected, "Receipt roster differs")
invocation = Counter()
residual = Counter()
joint = []
for stem, case in records.items():
    result = read_case(stem, "joint")
    passed = result["status"] == "pass"
    joint.append(passed)
    if case["published_pass"] != passed:
        residual[(case["published_category"], result["status"], result["phase"],
                  result.get("exception_type", ""))] += 1
    if "invocation_only" in case["arms"]:
        result = read_case(stem, "invocation_only")
        invocation[(result["status"], result["phase"])] += 1
report = {
    "schema": f"graybench_qhe_{args.archive_model}_normal_invocation_diagnostic_v1",
    "frozen_plan_sha256": hash_bytes(frozen.read_bytes()),
    "receipt_set_sha256": identity({name: hash_bytes((args.output / "cases" / name).read_bytes())
                                    for name in sorted(expected)}),
    "isolated_worker_calls": len(expected),
    "original_replay_vs_published": baseline["paired_verdicts"],
    "invocation_only_on_published_pass_test_failures": [
        {"status": status, "phase": phase, "count": count} for (status, phase), count in sorted(invocation.items())
    ],
    "joint_vs_published": contrast([case["published_pass"] for case in records.values()], joint),
    "joint_remaining_disagreements": [
        {"published": labels[0], "replay_status": labels[1], "replay_phase": labels[2],
         "exception": labels[3], "count": count} for labels, count in sorted(residual.items())
    ],
    "historical_runner_proven": False, "provider_requests": 0,
}
if args.mode == "run":
    save(args.output / "summary.json", report)
require((args.output / "summary.json").read_bytes() == canonical(report), "Summary differs")
print(json.dumps(report, sort_keys=True), flush=True)
