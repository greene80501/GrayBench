"""Check that the cited calls support each witness in Protected value review notes."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from graybench.identity import identity
from graybench.oracle_review import inspect_oracle_review
from graybench.provenance import source_manifest

WITNESS_GROUPS = ("alternatives", "rejections")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def case_outcomes(event, task):
    judgment = event["evidence"]["judgment"]
    manifest = judgment["manifest"]
    expected = task["cases"]
    ids = [case["case_id"] for case in expected]
    call_digests = [identity(case["call"]) for case in expected]
    require(
        event["judge_digest"] == identity(manifest) == task["protected_judge_digest"]
        and manifest["case_ids"] == ids
        and manifest["case_call_digests"] == call_digests,
        f"Frozen calls or judge differ for {event['task_key']}",
    )
    outcome = event["outcome"]
    if outcome == "candidate_error":
        receipts = judgment["candidate_execution"].get("case_receipts", ())
        require(
            [row["call_digest"] for row in receipts] == call_digests[: len(receipts)],
            f"Candidate call receipts differ for {event['task_key']}",
        )
        return {
            case_id: row["outcome"]
            for case_id, row in zip(ids[: len(receipts)], receipts, strict=True)
        }
    results = judgment["case_results"]
    require([row["case_id"] for row in results] == ids, "Semantic result order differs")
    require(all(type(row["passed"]) is bool for row in results), "Invalid semantic outcome")
    return {row["case_id"]: "pass" if row["passed"] else "fail" for row in results}


def read_controls(packet, cache, source):
    controls = {}
    for log in sorted(packet.glob("current-control-*.jsonl")):
        raw = log.read_bytes()
        digest = sha256(raw).hexdigest()
        report = inspect_oracle_review(log, cache)
        require(
            report["file_sha256"] == digest
            and report["source_digest"] == source
            and not report["unexpected_outcomes"],
            f"Current control log differs: {log.name}",
        )
        indexed = {row["case_key"]: row for row in report["controls"]}
        for line in raw.splitlines():
            event = json.loads(line)["event"]
            if event["kind"] != "result":
                continue
            key = event["task_key"]
            row = indexed[key]
            require(row["judge_predeclared"], f"Control judge was not frozen: {key}")
            controls[digest, key] = (row["case_digest"], event)
    return controls


def audit(packet, cache, notes_path):
    notes_raw = notes_path.read_bytes()
    notes = json.loads(notes_raw)["evidence"]
    source = source_manifest()["digest"]
    require(notes["source_digest"] == source, "Value notes bind a different engine")
    raw = (packet / "private-cases.json").read_bytes()
    require(
        sha256(raw).hexdigest() == notes["oracle_case_roster_sha256"],
        "Private roster differs from the notes",
    )
    tasks = {task["source_key"]: task for task in json.loads(raw)["tasks"]}
    controls = read_controls(packet, cache, source)
    outcomes = {}
    citations, calls, clauses, witness_files = Counter(), Counter(), 0, 0
    for key, requirements in notes["tasks"].items():
        task = tasks[key]
        private = {case["case_id"]: case["digest"] for case in task["cases"]}
        for clause in requirements:
            clauses += 1
            selected = clause["oracle_case_digests"]
            require(
                selected and all(private.get(case) == digest for case, digest in selected.items()),
                f"Cited cases differ for {key}/{clause['requirement_id']}",
            )
            for group in WITNESS_GROUPS:
                for name, witness in clause[group].items():
                    outcome = witness["outcome"]
                    citations[outcome] += 1
                    require(bool(witness["log_sha256s"]), f"Missing control log for {key}/{name}")
                    for digest in witness["log_sha256s"]:
                        binding = (digest, f"{key}/{name}")
                        case_digest, event = controls[binding]
                        require(
                            case_digest == witness["case_digest"] and event["outcome"] == outcome,
                            f"Witness identity differs for {key}/{name}",
                        )
                        if binding not in outcomes:
                            outcomes[binding] = case_outcomes(event, task)
                        witnessed = sum(outcomes[binding].get(case) == outcome for case in selected)
                        require(
                            witnessed == len(selected) if outcome == "pass" else witnessed > 0,
                            f"No matching cited calls for {key}/{clause['requirement_id']}/{name}",
                        )
                        calls[outcome] += witnessed
                        witness_files += 1
    return {
        "schema": "graybench_protected_value_witness_calls_v1",
        "source_digest": source,
        "notes_sha256": sha256(notes_raw).hexdigest(),
        "target_digest": notes["target_digest"],
        "task_cards": len(notes["tasks"]),
        "clauses": clauses,
        "witness_citations": citations,
        "verified_witness_log_bindings": witness_files,
        "cited_call_outcome_occurrences": calls,
        "provider_requests": 0,
        "candidate_executions": 0,
        "publication_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("notes", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    raw = (
        json.dumps(audit(args.packet, args.cache, args.notes), sort_keys=True, indent=2) + "\n"
    ).encode()
    if args.check:
        require(args.receipt.read_bytes().replace(b"\r\n", b"\n") == raw, "Receipt differs")
    else:
        with args.receipt.open("xb") as output:
            output.write(raw)
    print(sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
