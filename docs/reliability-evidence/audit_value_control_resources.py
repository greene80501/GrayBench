"""Measure recorded resource use for passing Protected fresh-container controls."""

import argparse
import json
from datetime import datetime
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from graybench.oracle_review import inspect_oracle_review
from graybench.protected_value_contract import FRESH_CASE_CONTAINERS_V3, fresh_candidate_budgets_ns
from graybench.provenance import source_manifest


def elapsed_ns(start, finish):
    difference = datetime.fromisoformat(finish) - datetime.fromisoformat(start)
    microseconds = (difference.days * 86400 + difference.seconds) * 1_000_000
    return (microseconds + difference.microseconds) * 1000


def passed_resource_rows(path, cache, source):
    checked = inspect_oracle_review(path, cache)
    raw = path.read_bytes()
    if (
        checked["file_sha256"] != sha256(raw).hexdigest()
        or checked["source_digest"] != source
        or checked["unexpected_outcomes"]
        or any(not row["judge_predeclared"] for row in checked["controls"])
    ):
        raise ValueError(f"Log is not verified current-source evidence: {path.name}")
    starts, rows = {}, []
    for line in raw.splitlines():
        event = json.loads(line)["event"]
        if event["kind"] == "started":
            starts[event["task_key"]] = event["at"]
        if event["kind"] != "result" or event["outcome"] != "pass":
            continue
        judgment = event["evidence"]["judgment"]
        execution = judgment.get("candidate_execution")
        if not execution or execution["manifest"]["case_execution"] != FRESH_CASE_CONTAINERS_V3:
            raise ValueError("Passing control does not record the expected execution policy")
        cases = execution["case_receipts"]
        captures = [row["capture"] for row in cases]
        if (
            not captures
            or [row["outcome"] for row in cases] != ["returned"] * len(cases)
            or not all(row["passed"] is True for row in judgment["case_results"])
        ):
            raise ValueError("Passing control has unresolved case evidence")
        per_case, budget = fresh_candidate_budgets_ns(
            execution["manifest"]["timeout_seconds"], len(cases)
        )
        active = [capture["candidate_elapsed_ns"] for capture in captures]
        elapsed = elapsed_ns(starts[event["task_key"]], event["at"])
        if min(active) < 0 or elapsed < sum(active):
            raise ValueError("Recorded candidate and wall times disagree")
        rows.append(
            {
                "control": event["task_key"],
                "cases": len(cases),
                "elapsed_ns": elapsed,
                "candidate_ns": sum(active),
                "maximum_candidate_ns": max(active),
                "per_case_budget_ns": per_case,
                "aggregate_budget_ns": budget,
                "output_bytes": sum(capture["output_bytes"] for capture in captures),
                "output_limit_bytes": execution["manifest"]["output_limit"],
                "startup_rechecks": sum("startup_recheck" in capture for capture in captures),
            }
        )
    return checked["file_sha256"], rows


def aggregate(rows):
    if not rows:
        raise ValueError("No passing fresh-container controls")
    wall = sum(row["elapsed_ns"] for row in rows)
    active = sum(row["candidate_ns"] for row in rows)
    peak_time = max(rows, key=lambda row: Fraction(row["candidate_ns"], row["aggregate_budget_ns"]))
    peak_case = max(
        rows, key=lambda row: Fraction(row["maximum_candidate_ns"], row["per_case_budget_ns"])
    )
    peak_output = max(
        rows, key=lambda row: Fraction(row["output_bytes"], row["output_limit_bytes"])
    )
    return {
        "passes": len(rows),
        "calls": sum(row["cases"] for row in rows),
        "elapsed_ns": wall,
        "candidate_ns": active,
        "outside_candidate_window_ns": wall - active,
        "peak_aggregate_budget": {
            "control": peak_time["control"],
            "candidate_ns": peak_time["candidate_ns"],
            "budget_ns": peak_time["aggregate_budget_ns"],
        },
        "peak_output": {
            "control": peak_output["control"],
            "output_bytes": peak_output["output_bytes"],
            "budget_bytes": peak_output["output_limit_bytes"],
        },
        "peak_single_case_budget": {
            "control": peak_case["control"],
            "candidate_ns": peak_case["maximum_candidate_ns"],
            "budget_ns": peak_case["per_case_budget_ns"],
        },
        "startup_rechecks": sum(row["startup_rechecks"] for row in rows),
    }


def audit(packet, cache):
    source = source_manifest()["digest"]
    logs, rows = {}, []
    for path in sorted(packet.glob("current-control-*.jsonl")):
        digest, recorded = passed_resource_rows(path, cache, source)
        if path.name != f"current-control-{digest}.jsonl":
            raise ValueError("Log name does not bind its exact bytes")
        logs[digest] = aggregate(recorded) if recorded else {"passes": 0, "calls": 0}
        rows.extend(recorded)
    return {
        "schema": "graybench_fresh_value_control_resources_v1",
        "engine_source_digest": source,
        "records": "passing authored controls in the named packet",
        "timing_scope": "UTC result minus start, and worker candidate time from ready to exit",
        "logs": logs,
        "combined": aggregate(rows),
        "provider_requests": 0,
        "candidate_executions": 0,
        "publication_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = audit(args.packet, args.cache)
    raw = (json.dumps(report, sort_keys=True, indent=2) + "\n").encode()
    if args.check:
        if args.receipt.read_bytes().replace(b"\r\n", b"\n") != raw:
            raise ValueError("Resource receipt differs")
    else:
        with args.receipt.open("xb") as handle:
            handle.write(raw)
    print(sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
