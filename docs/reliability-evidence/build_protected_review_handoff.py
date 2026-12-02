"""Build a reviewable packet from the current Protected plans and retained controls."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from build_current_admission_review import build
from graybench.identity import canonical
from graybench.signed_admission_reviews import make_review_target
from review_recipe_oracles import NOTES_METHOD, recipe_evidence


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def retain(directory, name, value, *, check):
    path = directory / name
    raw = canonical(value)
    if check:
        require(raw == path.read_bytes(), f"Review file differs: {name}")
    else:
        with path.open("xb") as stream:
            stream.write(raw)
    return digest(path)


def sources(base, extra):
    entries = read(base / "manifest.json")["reviews"]
    files = []
    for item in entries:
        name = item["file"]
        if not name.startswith("current-control-"):
            continue
        require(Path(name).name == name, "Expected a packet-local review log")
        path = base / name
        require(digest(path) == item["sha256"], f"Prior packet log differs: {name}")
        files.append(path)
    files.extend(extra)
    require(len(files) == len({digest(path) for path in files}), "Duplicate review log")
    return tuple(files)


def requirement_map(paths, cards, coverage):
    tasks, findings = {}, {}
    for path in paths:
        group = read(path)
        rows = group["tasks"]
        require(not (set(tasks) & set(rows)), f"Duplicate requirements in {path.name}")
        tasks.update(rows)
        findings.update(group.get("finding_requirements", {}))
    require(set(tasks) == set(cards), "Requirements differ from the current control roster")
    for key, rows in tasks.items():
        require(len(rows) == cards[key]["current_source_requirement_links"], f"Clause count differs for {key}")
        expected = {sha256(text.encode()).hexdigest(): text for text in coverage[key]["known_findings"]}
        if key.endswith("/qiskitHumanEval/113"):
            # The recorded controls reject a plain dictionary and unchanged depth.
            require(
                list(expected.values()) == ["Upstream accepts a constant dictionary in place of computed PropertySet metrics"],
                "The Task 113 finding changed",
            )
            require(
                {"property-set", "post-removal-depth"}.issubset({row["requirement_id"] for row in rows}),
                "The expected Task 113 witnesses are missing",
            )
            findings[key] = {next(iter(expected)): ["property-set", "post-removal-depth"]}
        mapped = findings.setdefault(key, {})
        require(set(mapped) == set(expected), f"Finding evidence differs for {key}")
    return {"schema_version": "2", "tasks": tasks, "finding_requirements": findings}


def handoff(args):
    packet = args.output / "packet"
    logs = sources(args.prior_packet, args.control_log)
    if not args.check:
        args.output.mkdir()
        build(args.cache, args.normal, args.hard, packet, include_recipe_oracles=True, control_logs=logs)
    report = read(packet / "report.json")
    coverage = read(packet / "coverage.json")["tasks"]
    audit = read(packet / "audit.json")
    worklist = read(args.worklist)
    cards = {row["card"]: row for row in worklist}
    offline = {key for key, row in coverage.items() if row["disposition"] == "pending_independent_review"}
    require(set(cards) == offline and len(offline) == len(cards) == len(worklist), "Offline roster differs")
    require(not any(row["independent_review_complete"] for row in worklist), "Expected unsigned review material")
    require(
        all(row["known_findings"] == len(coverage[key]["known_findings"]) for key, row in cards.items()),
        "Worklist findings differ from the frozen inventory",
    )
    current = {key: row for key, row in cards.items() if row["current_source_controls"]}
    historical = {
        key: row for key, row in cards.items()
        if not row["current_source_controls"] and row["predecessor_controls"]
    }
    uncovered = sorted(set(cards) - set(current) - set(historical))
    lineage = read(args.lineage_receipt)
    require(
        lineage["current_source"] == report["source_digest"]
        and lineage["predecessor_controlled_cards_with_matching_inputs"] == len(historical)
        and all(row["predecessor_execution_inputs_match"] for row in historical.values()),
        "Earlier source evidence differs from its reconciliation",
    )

    log_digests = {digest(path) for path in logs}
    actual_digests = {
        item["file_sha256"] for item in audit["artifacts"] if item["source_digest"] == report["source_digest"]
    }
    require(actual_digests == log_digests, "The packet contains a different set of current control logs")
    observations = [
        row for item in audit["tasks"] for row in item["controls"]
        if row["artifact_file_sha256"] in log_digests
    ]
    unmatched = {
        (row["artifact_file_sha256"], row["task_key"]) for row in observations
        if row["actual"] != row["expected"]
    }
    counts = Counter()
    for row in observations:
        require(row["declared_frozen_judge_matches_card"], "Unbound current control")
        if (row["artifact_file_sha256"], row["task_key"]) not in unmatched:
            counts[row["task_key"]] += 1
    require(
        counts == {key: row["current_source_controls"] for key, row in current.items()},
        "Current control counts differ from the reconciled worklist",
    )

    value_keys = {key for key in offline if coverage[key]["condition"]["recipe"] == "protected-value-v1"}
    recipe_keys = offline - value_keys
    require(set(current).issubset(recipe_keys), "Expected recipe conditions for the current requirement notes")
    value_target, _ = make_review_target(packet, args.cache, sorted(value_keys), oracle_roster=packet / "private-cases.json")
    recipe_target, _ = make_review_target(packet, args.cache, sorted(recipe_keys))
    control_target, _ = make_review_target(packet, args.cache, sorted(current))
    targets = {
        "all-recipe": recipe_target, "all-value": value_target, "recipe-with-current-controls": control_target,
    }
    artifacts = {
        name: {"digest": target.digest, "cards": len(target.card_digests), "file_sha256": retain(
            args.output, f"{name}-target.json", target.model_dump(mode="json"), check=args.check
        )}
        for name, target in targets.items()
    }
    requirements = requirement_map(args.requirements, current, coverage)
    requirements_sha = retain(args.output, "recipe-requirements.json", requirements, check=args.check)
    notes = recipe_evidence(packet, args.cache, args.normal, args.hard, control_target,
                            requirements=args.output / "recipe-requirements.json", control_log=logs)
    require(set(notes["requirements"]["tasks"]) == set(current), "Replayed notes omit a current card")
    notes_sha = retain(args.output, "recipe-unsigned-notes.json", {
        "method": NOTES_METHOD, "evidence": notes, "assessment": "",
    }, check=args.check)
    summary = {
        "schema": "graybench_current_protected_review_handoff_v1",
        "engine_source_digest": report["source_digest"],
        "packet_manifest_sha256": report["manifest_sha256"], "coverage_sha256": report["coverage_sha256"],
        "worklist_sha256": digest(args.worklist), "earlier_lineage_receipt_sha256": digest(args.lineage_receipt),
        "setup_sha256": {"normal": digest(args.normal), "hard": digest(args.hard)},
        "offline_cards": len(cards), "prior_cards_with_matching_inputs": len(historical),
        "current_cards": len(current), "no_targeted_controls": uncovered,
        "current_controls": report["current_controls"], "targets": artifacts,
        "current_controls_counted_in_worklist": sum(counts.values()),
        "recipe_requirement_links": sum(map(len, notes["requirements"]["tasks"].values())),
        "known_finding_links": sum(map(len, notes["requirements"]["finding_evidence"].values())),
        "recipe_requirements_sha256": requirements_sha, "recipe_unsigned_notes_sha256": notes_sha,
        "independent_reviews": 0, "provider_requests": 0, "publication_eligible": False,
    }
    retain(args.output, "handoff-receipt.json", summary, check=args.check)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "normal", "hard", "worklist", "lineage_receipt", "prior_packet", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--control-log", type=Path, action="append", default=[])
    parser.add_argument("--requirements", type=Path, action="append", required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    print(json.dumps(handoff(args), sort_keys=True))


if __name__ == "__main__":
    main()
