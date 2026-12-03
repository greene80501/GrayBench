"""Replay two fixed positional rules on saved Haiku replies with competing functions."""
import argparse
import ast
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

from audit_published_replication import Evidence, IMAGE, OFFLINE_IDS, WORKER_SHA256, haiku_parser_replay
from audit_task125_namespace import run_worker
from graybench.datasets import load_suite
from graybench.extraction import FENCE_V3, PYTHON_FENCE_INFO, _fence_blocks, extract
from graybench.identity import canonical, identity

policy = "unique_entrypoint_fence_v7"
rules = ("first_matching", "last_matching")
def sha(raw):
    return sha256(raw).hexdigest()

def save(path, value):
    raw = canonical(value)
    if path.exists():
        assert path.read_bytes() == raw
    else:
        with path.open("xb") as stream:
            stream.write(raw)

def matching_blocks(reply, entry):
    for block in _fence_blocks(reply, FENCE_V3, indented=True):
        if block.info.strip().lower() not in PYTHON_FENCE_INFO:
            continue
        try:
            tree = ast.parse(block.code)
        except SyntaxError:
            continue
        if any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == entry
               for node in tree.body):
            yield block

assert sha(args.worker.read_bytes()) == WORKER_SHA256
inputs = Evidence(args.archive)
baseline = haiku_parser_replay(inputs)
task_index = {task.public.task_id: task for task in load_suite("normal", args.archive / "haiku-dataset")}
payloads, cases = {}, {}
for number in sorted(OFFLINE_IDS):
    task = task_index[f"qiskitHumanEval/{number}"]
    stem = f"normal-{number:03d}"
    reply = inputs.json(f"fresh/haiku/batch/answers/{stem}.json")["text"]
    accepted = extract(reply, task.public, policy)
    if not accepted.error:
        continue
    blocks = tuple(matching_blocks(reply, task.public.entry_point))
    assert len(blocks) >= 2
    cases[stem] = {
        "response_sha256": sha(reply.encode()), "matching_blocks": len(blocks), "payloads": {},
    }
    for rule, block in zip(rules, (blocks[0], blocks[-1]), strict=True):
        selected = extract(block.code, task.public, policy)
        if selected.error:
            cases[stem]["payloads"][rule] = {"block_text_sha256": sha(block.code.encode()),
                                                "extraction_error": selected.error}
            continue
        payload = {
            "protocol": "qhe-native-worker-v1", "suite": "normal", "code": selected.code,
            "public_prefix": selected.public_prefix, "entry_point": task.public.entry_point,
            "test": task.upstream_test, "exception_policy": "test_exception_is_failure_v1",
        }
        cases[stem]["payloads"][rule] = {
            "block_text_sha256": sha(block.code.encode()), "payload_sha256": identity(payload),
        }
        payloads[stem, rule] = payload
assert len(cases) == 33 and baseline["v4"]["passes"] == 56
plan = {
    "schema": "graybench_haiku_ambiguous_position_plan_v1",
    "cases": cases, "baseline": baseline["v4"],
    "input_receipts_sha256": identity(inputs.hashes), "policy": policy,
    "image": IMAGE, "worker_sha256": WORKER_SHA256, "model_calls": 0,
}
plan_path = args.output / "plan.json"
if args.mode == "plan":
    args.output.mkdir()
    save(plan_path, plan)
    print(f"Frozen {len(cases)} responses and {len(payloads)} positional judgments.", flush=True)
    raise SystemExit
assert plan_path.read_bytes() == canonical(plan)

def case_path(stem, rule):
    return args.output / f"{stem}-{rule}.json"

if args.mode == "run":
    with tempfile.TemporaryDirectory(prefix="graybench-haiku-ambiguity-") as temporary:
        folder = Path(temporary)
        folder.chmod(0o755)
        worker = folder / "native-worker.py"
        shutil.copyfile(args.worker, worker)
        worker.chmod(0o444)
        for (stem, rule), payload in payloads.items():
            path = case_path(stem, rule)
            if path.exists():
                continue
            observed = run_worker(worker, payload, record_worker_timeout=True)
            save(path, {"case": stem, "rule": rule, "image": IMAGE,
                        "payload_sha256": identity(payload), "observed": observed})

hashes = {}
counts = {rule: Counter(
    "extraction_rejection" for case in cases.values() if "extraction_error" in case["payloads"][rule]
) for rule in rules}
passes = {rule: set() for rule in rules}
for (stem, rule), payload in payloads.items():
    path = case_path(stem, rule)
    raw = path.read_bytes()
    result = json.loads(raw)
    assert (result["case"], result["rule"]) == (stem, rule)
    assert result["image"] == IMAGE and result["payload_sha256"] == identity(payload)
    status = result["observed"]["status"]
    assert status in {"pass", "fail", "candidate_error", "timeout"}
    if status == "pass":
        passes[rule].add(stem)
    counts[rule][status] += 1
    hashes[path.name] = sha(raw)

report = {
    "schema": "graybench_haiku_ambiguous_position_diagnostic_v1",
    "model": baseline["model"], "plan_sha256": sha(plan_path.read_bytes()),
    "receipts_sha256": identity(hashes), "baseline": baseline["v4"], "ambiguous_responses": 33,
    "isolated_judgments": len(payloads),
    "position_only_outcomes": {rule: dict(outcomes) for rule, outcomes in counts.items()},
    "passes_with_fallback": {rule: baseline["v4"]["passes"] + len(passes[rule]) for rule in rules},
    "passing_overlap": len(passes[rules[0]] & passes[rules[1]]),
    "paper_possible_passes_on_shared_ids": baseline["published_possible_passes_on_shared_ids"],
    "provider_calls": 0, "publication_eligible": False,
}
if args.mode == "run":
    save(args.output / "summary.json", report)
assert (args.output / "summary.json").read_bytes() == canonical(report)
assert {path.name for path in args.output.glob("normal-*.json")} == set(hashes)
print(json.dumps(report, sort_keys=True))
