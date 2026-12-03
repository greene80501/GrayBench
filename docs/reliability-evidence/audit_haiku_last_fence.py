"""Verify the Haiku Normal last-delimiter replay from retained Native receipts."""

import argparse
import json
from collections import Counter
from pathlib import Path

from audit_published_replication import (
    ALTERNATE,
    HAIKU,
    IMAGE,
    OFFLINE_IDS,
    PRIMARY,
    WORKER_SHA256,
    Evidence,
    digest,
    haiku_parser_replay,
    require,
    task_id,
    verdict,
)
from graybench.datasets import load_suite
from graybench.extraction import extract
from graybench.identity import identity

LIVE_CODE_BENCH_REVISION = "28fef95ea8c9f7a547c8329f2cd3d32b92c1fa24"
REPLAY_DIR = "haiku-last-fence-20261201"
POLICY = "unique_entrypoint_fence_v5"


def last_delimiter_segment(reply):
    lines = reply.split("\n")
    delimiters = [i for i, line in enumerate(lines) if "```" in line]
    if len(delimiters) < 2:
        return ""
    return "\n".join(lines[delimiters[-2] + 1:delimiters[-1]])


def payload_digest(task, candidate):
    if candidate.error:
        return None
    return identity({
        "protocol": "qhe-native-worker-v1",
        "suite": "normal",
        "code": candidate.code,
        "public_prefix": candidate.public_prefix,
        "entry_point": task.public.entry_point,
        "test": task.upstream_test,
        "exception_policy": "test_exception_is_failure_v1",
    })


def audit(archive):
    baseline = Evidence(archive)
    comparison = Evidence(archive / REPLAY_DIR)
    historical = haiku_parser_replay(baseline)
    plan = comparison.json("plan.json")
    require(
        plan["livecodebench_source"] == LIVE_CODE_BENCH_REVISION
        and plan["roster"] == sorted(OFFLINE_IDS)
        and plan["model"] == HAIKU and plan["suite"] == "normal"
        and plan["image"] == IMAGE and plan["worker_sha256"] == WORKER_SHA256
        and plan["paid_api_calls"] == 0 and plan["candidate_selection_uses_test_results"] is False,
        "Last-delimiter plan differs",
    )
    tasks = {task.public.task_id: task for task in load_suite("normal", archive / "haiku-dataset")}
    rows = []
    rerun_files = set()
    for number in plan["roster"]:
        stem = f"normal-{number:03d}.json"
        task = tasks[task_id(number)]
        raw = baseline.json(f"fresh/haiku/batch/answers/{stem}")["text"]
        v1 = payload_digest(task, extract(raw, task.public, PRIMARY))
        v4 = payload_digest(task, extract(raw, task.public, ALTERNATE))
        v5 = payload_digest(task, extract(raw, task.public, POLICY))
        require(v4 == v5, f"Version 5 changes the baseline payload at {stem}")
        route = f"extraction-sensitivity/haiku/normal/{stem}" if v1 != v4 else (
            f"fresh/haiku/batch/verdicts/{stem}"
        )
        previous = baseline.json(route)["status"]
        segment = last_delimiter_segment(raw)
        alternate_digest = payload_digest(task, extract(segment, task.public, POLICY))
        if alternate_digest is None:
            actual, disposition = "candidate_error", "extraction"
        elif alternate_digest == v5:
            actual, disposition = previous, "identical_worker_payload"
        else:
            rerun_files.add(stem)
            after = verdict(comparison, f"verdicts/{stem}", task.public, "normal",
                            task.upstream_test, segment, POLICY)
            require(after["payload_sha256"] == alternate_digest,
                    f"Alternate payload differs at {stem}")
            actual, disposition = after["status"], "changed_worker_payload"
        rows.append({
            "task_id": task.public.task_id,
            "response_sha256": digest(raw),
            "selected_code_text_sha256": digest(segment),
            "old_payload_sha256": v5,
            "new_payload_sha256": alternate_digest,
            "before_extraction_rejection": v5 is None,
            "before_status": previous,
            "last_fence_status": actual,
            "disposition": disposition,
        })
    require(plan["input_receipt_digest"] == identity(baseline.hashes), "Baseline receipts differ")
    require({path.name for path in (comparison.root / "verdicts").glob("*.json")} == rerun_files,
            "Unexpected alternate verdict receipts")
    require(comparison.json("cases.json") == rows, "Paired case assignments differ")
    before = Counter(row["before_status"] for row in rows)
    after = Counter(row["last_fence_status"] for row in rows)
    require(before["pass"] == historical["v4"]["passes"], "Baseline pass count differs")
    report = {
        "answers": len(rows),
        "baseline_outcomes": dict(before),
        "last_fence_outcomes": dict(after),
        "gained_passes": sum(
            row["before_status"] != "pass" and row["last_fence_status"] == "pass" for row in rows
        ),
        "lost_passes": sum(
            row["before_status"] == "pass" and row["last_fence_status"] != "pass" for row in rows
        ),
        "gained_from_extraction_rejections": sum(
            row["before_extraction_rejection"] and row["last_fence_status"] == "pass"
            for row in rows
        ),
        "replay_dispositions": dict(Counter(row["disposition"] for row in rows)),
        "cases_sha256": identity(rows),
        "provider_calls": 0,
    }
    require(comparison.json("summary.json") == report, "Last-delimiter replay summary differs")
    return {
        **report,
        "model": HAIKU,
        "suite": "normal",
        "image": IMAGE,
        "worker_sha256": WORKER_SHA256,
        "livecodebench_source": LIVE_CODE_BENCH_REVISION,
        "input_receipt_digest": plan["input_receipt_digest"],
        "verified_replay_receipt_digest": identity(comparison.hashes),
        "publication_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    raw = (json.dumps(audit(args.archive), indent=2, sort_keys=True) + "\n").encode()
    if args.check:
        require(args.receipt.read_bytes() == raw, "Verified receipt differs")
        print("Verified the Haiku last-delimiter replay.")
    else:
        with args.receipt.open("xb") as output:
            output.write(raw)


if __name__ == "__main__":
    main()
