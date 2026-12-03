"""Inventory current control and review evidence on every pinned QHE task card."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from graybench.admission_bundle import load_verified_admission_bundle
from graybench.bundle_signature import read_regular_file
from graybench.identity import canonical
from graybench.protected_value_contract import ProtectedValueContract
from graybench.signed_admission_reviews import load_review_target
from graybench.task_admission import admission_blockers, require_current_finding_registry

SCHEMA = "graybench_protected_packet_review_coverage_v1"
MAX_REPORT_BYTES = 32 * 1024 * 1024


def read(path):
    raw = read_regular_file(path, limit=MAX_REPORT_BYTES, label=path.name)
    return json.loads(raw), sha256(raw).hexdigest()


def require(check, detail):
    if not check:
        raise ValueError(detail)


def audit(packet, cache, target_path, notes_path, witness_path):
    inventory, _, verified = load_verified_admission_bundle(packet, cache)
    require_current_finding_registry(inventory)
    require(verified["inventory_source_matches_running_source"], "Different engine source")

    target = load_review_target(target_path)
    require(
        target.bundle_manifest_sha256 == verified["manifest_sha256"]
        and target.audit_sha256 == verified["audit_sha256"]
        and target.inventory_digest == inventory.digest
        and target.inventory_source_digest == inventory.source_digest,
        "The target does not bind the verified bundle",
    )
    notes, notes_sha256 = read(notes_path)
    evidence = notes["evidence"]
    witness, witness_sha256 = read(witness_path)
    selected = evidence["tasks"]
    require(
        evidence["target_digest"] == witness["target_digest"] == target.digest
        and evidence["source_digest"] == witness["source_digest"] == inventory.source_digest
        and evidence["oracle_case_roster_sha256"] == target.oracle_case_roster_sha256
        and witness["notes_sha256"] == notes_sha256
        and witness["task_cards"] == len(selected)
        and witness["clauses"] == sum(map(len, selected.values()))
        and set(selected) == set(target.card_digests),
        "The notes or call-level receipt differ from the frozen target",
    )

    coverage, coverage_sha256 = read(packet / "coverage.json")
    audit_report, audit_sha256 = read(packet / "audit.json")
    require(
        coverage_sha256 == evidence["coverage_sha256"]
        and audit_sha256 == verified["audit_sha256"]
        and coverage["engine_source_digest"] == inventory.source_digest,
        "Packet coverage or audit data changed",
    )
    rows = {row["task_key"]: row for row in audit_report["tasks"]}
    source_by_log = {row["file_sha256"]: row["source_digest"] for row in audit_report["artifacts"]}
    worklist, counts = [], {}
    for suite in ("normal", "hard"):
        suite_counts = Counter()
        for card in inventory.cards:
            if card.source_suite != suite:
                continue
            key = card.source_key
            task = coverage["tasks"][key]
            controls = rows[key]["controls"]
            require(
                card.source_task_digest
                == task["source_task_digest"]
                == rows[key]["source_task_digest"],
                f"Source task differs in review records: {key}",
            )
            if card.external_service:
                suite_counts["excluded_external_service"] += 1
                require(key not in selected, f"Service task is in offline notes: {key}")
                continue

            condition = task["condition"]
            value_contract = task.get("protected_value_contract")
            route = "value" if value_contract is not None else "recipe"
            contract_digest = (
                ProtectedValueContract.model_validate_json(canonical(value_contract)).digest
                if value_contract is not None
                else task["protected_public_digest"]
            )
            require(
                card.public_contract_digest == contract_digest
                and card.protected_judge_digest == task["judge_digest"],
                f"Frozen judge or public contract differs: {key}",
            )
            current = [
                control
                for control in controls
                if control["declared_frozen_judge_matches_card"]
                and source_by_log[control["artifact_file_sha256"]] == inventory.source_digest
            ]
            require(
                all(control["actual"] == control["expected"] for control in current),
                f"Control mismatch: {key}",
            )
            frozen_notes = key in selected
            if frozen_notes:
                require(
                    current and target.card_digests[key] == card.digest,
                    f"Notes reference an unbound card: {key}",
                )
            outcomes = Counter(control["actual"] for control in current)
            suite_counts["offline_cards"] += 1
            suite_counts[f"{route}_cards"] += 1
            suite_counts["cards_with_controls_in_packet"] += bool(current)
            suite_counts["cards_with_verified_notes"] += frozen_notes
            suite_counts["cards_without_notes_in_target"] += not frozen_notes
            suite_counts["known_finding_cards_without_notes"] += (
                bool(card.known_findings) and not frozen_notes
            )
            suite_counts["current_source_controls_in_packet"] += len(current)
            blockers = admission_blockers(card)
            suite_counts["independent_review_missing"] += "independent_review_missing" in blockers
            worklist.append(
                {
                    "card": key,
                    "condition": condition,
                    "source_task_digest": card.source_task_digest,
                    "judge_digest": card.protected_judge_digest,
                    "known_findings": len(card.known_findings),
                    "bound_controls_in_packet": dict(outcomes),
                    "archived_control_links_outside_current_binding": len(controls) - len(current),
                    "linked_public_clauses": len(selected.get(key, ())),
                    "inventory_admission_blockers": blockers,
                }
            )
        counts[suite] = dict(suite_counts)

    require(
        sum(row["current_source_controls_in_packet"] for row in counts.values())
        == verified["inventory_source_bound_control_count"],
        "Task counters differ from the bundle's verified control count",
    )
    return {
        "schema": SCHEMA,
        "engine_source_digest": inventory.source_digest,
        "inventory_digest": inventory.digest,
        "bundle_manifest_sha256": verified["manifest_sha256"],
        "target_digest": target.digest,
        "notes_sha256": notes_sha256,
        "call_witness_receipt_sha256": witness_sha256,
        "suites": counts,
        "provider_requests": 0,
        "candidate_executions": 0,
        "publication_eligible": False,
    }, worklist


def write(path, payload, check):
    data = (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode()
    if check:
        require(path.read_bytes().replace(b"\r\n", b"\n") == data, f"Changed report: {path.name}")
    else:
        with path.open("xb") as file:
            file.write(data)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("packet", "cache", "target", "notes", "witness", "report"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--worklist", type=Path)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    report, tasks = audit(args.packet, args.cache, args.target, args.notes, args.witness)
    write(args.report, report, args.check)
    if args.worklist:
        write(args.worklist, {"summary": report, "tasks": tasks}, args.check)
    print(json.dumps(report["suites"], sort_keys=True))


if __name__ == "__main__":
    main()
