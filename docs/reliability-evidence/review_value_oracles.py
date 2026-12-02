"""Bind Protected value requirements and signed assessments to a replayed packet."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from build_current_admission_review import RECIPE_ORACLES_FILE, replay_packet, write_json
from graybench.binary_comparison import load_binary_json
from graybench.bundle_signature import read_regular_file
from graybench.contracts import Contract
from graybench.fs_paths import readable_path
from graybench.identity import canonical
from graybench.signed_admission_reviews import (
    MAX_NOTES_BYTES,
    load_review_target,
    make_review_target,
    verify_admission_reviews,
)
from pydantic import Field
from review_recipe_oracles import ControlName, FindingDigest, RequirementNames, bind_known_findings

METHOD = "value-review-notes-v1"
MIB = 1024 * 1024


class ValueClause(Contract):
    requirement_id: ControlName
    public_clause: str = Field(min_length=1)
    oracle_cases: RequirementNames
    alternatives: RequirementNames
    rejections: dict[ControlName, Literal["fail", "candidate_error"]] = Field(min_length=1)


class ValueRequirements(Contract):
    schema_version: Literal["1"]
    tasks: dict[str, Annotated[tuple[ValueClause, ...], Field(min_length=1)]]
    finding_requirements: dict[str, dict[FindingDigest, RequirementNames]]


def checked_json(path, expected, limit):
    raw = read_regular_file(path, limit=limit, label=path.name)
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"{path.name} changed after replay")
    return load_binary_json(raw)


def bind_card(key, clauses, public, private, observations):
    cases = {case["case_id"]: case["digest"] for case in private["cases"]}
    controls = {}
    for row in observations:
        controls.setdefault(row["case_key"].rsplit("/", 1)[1], []).append(row)

    def witness(name, outcome):
        matches = controls.get(name, ())
        digests = {row["case_digest"] for row in matches}
        if len(digests) != 1 or any(
            row["expected"] != outcome or row["actual"] != outcome for row in matches
        ):
            raise ValueError(f"No consistent recorded {outcome} for {key}/{name}")
        return {
            "case_digest": next(iter(digests)),
            "outcome": outcome,
            "log_sha256s": sorted({row["artifact_file_sha256"] for row in matches}),
        }

    if len({clause.requirement_id for clause in clauses}) != len(clauses):
        raise ValueError(f"Duplicate requirement for {key}")
    result = []
    for clause in clauses:
        if not clause.public_clause.strip() or clause.public_clause not in public["prompt"]:
            raise ValueError(f"Clause is missing from the public value prompt for {key}")
        if len(set(clause.oracle_cases)) != len(clause.oracle_cases) or set(
            clause.oracle_cases
        ) - cases.keys():
            raise ValueError(f"Unknown or duplicate private oracle case for {key}")
        if len(set(clause.alternatives)) != len(clause.alternatives) or set(
            clause.alternatives
        ) & clause.rejections.keys():
            raise ValueError(f"Conflicting witness names for {key}")
        result.append(
            {
                "requirement_id": clause.requirement_id,
                "public_clause": clause.public_clause,
                "oracle_case_digests": {name: cases[name] for name in clause.oracle_cases},
                "alternatives": {name: witness(name, "pass") for name in clause.alternatives},
                "rejections": {
                    name: witness(name, outcome) for name, outcome in clause.rejections.items()
                },
            }
        )
    return result


def value_evidence(packet, cache, normal, hard, target, mapping_file, *, condition_map=None):
    packet = readable_path(packet)
    roster_path = packet / "private-cases.json"
    if target.oracle_case_roster_sha256 is None:
        raise ValueError("Use a value task target bound to the private oracle roster")
    report = replay_packet(
        cache,
        normal,
        hard,
        packet,
        include_recipe_oracles=(packet / RECIPE_ORACLES_FILE).is_file(),
        condition_map=condition_map,
    )
    rebound, _ = make_review_target(packet, cache, target.card_digests, oracle_roster=roster_path)
    if target != rebound or target.bundle_manifest_sha256 != report["manifest_sha256"]:
        raise ValueError("The value review target differs from the replayed packet")
    coverage = checked_json(packet / "coverage.json", report["coverage_sha256"], 16 * MIB)["tasks"]
    roster = checked_json(roster_path, target.oracle_case_roster_sha256, 32 * MIB)
    private = {task["source_key"]: task for task in roster["tasks"]}
    audit = checked_json(packet / "audit.json", target.audit_sha256, 32 * MIB)
    current_logs = {
        row["file_sha256"]
        for row in audit["artifacts"]
        if row["source_digest"] == target.inventory_source_digest
    }
    current = {
        task["task_key"]: [
            row
            for row in task["controls"]
            if row["declared_frozen_judge_matches_card"]
            and row["artifact_file_sha256"] in current_logs
        ]
        for task in audit["tasks"]
    }
    raw = read_regular_file(mapping_file, limit=4 * MIB, label="Value requirement map")
    mapping = ValueRequirements.model_validate_json(canonical(load_binary_json(raw)))
    selected = set(target.card_digests)
    if set(mapping.tasks) != selected or set(mapping.finding_requirements) != selected:
        raise ValueError("Requirement map and finding links must cover the selected value cards")
    bound = {
        key: bind_card(
            key, clauses, coverage[key]["protected_public"], private[key], current[key]
        )
        for key, clauses in sorted(mapping.tasks.items())
    }
    return {
        "target_digest": target.digest,
        "source_digest": target.inventory_source_digest,
        "coverage_sha256": report["coverage_sha256"],
        "oracle_case_roster_sha256": target.oracle_case_roster_sha256,
        "requirements_sha256": sha256(raw).hexdigest(),
        "tasks": bound,
        "finding_evidence": bind_known_findings(mapping.finding_requirements, coverage, bound),
    }


def verify_reviews(packet, cache, target, evidence, signers, reviews, *, verify_at):
    packet = readable_path(packet)
    note_digests = []
    for _, note, _ in reviews:
        raw = read_regular_file(note, limit=MAX_NOTES_BYTES, label="Value review notes")
        record = load_binary_json(raw)
        if (
            not isinstance(record, dict)
            or set(record) != {"method", "evidence", "assessment"}
            or record["method"] != METHOD
            or record["evidence"] != evidence
            or not isinstance(record["assessment"], str)
            or not record["assessment"].strip()
        ):
            raise ValueError("Signed value assessment does not bind the replayed evidence")
        note_digests.append(sha256(raw).hexdigest())
    result = verify_admission_reviews(
        target,
        packet,
        cache,
        signers,
        reviews,
        verify_at=verify_at,
        oracle_roster=packet / "private-cases.json",
    )
    if sorted(note_digests) != sorted(item["review_sha256"] for item in result["reviews"]):
        raise ValueError("Value review notes changed during verification")
    return {**result, "value_evidence": evidence}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("notes", "verify"):
        options = commands.add_parser(command)
        for name in ("packet", "cache", "normal", "hard", "target", "requirements", "output"):
            options.add_argument(name, type=Path)
        options.add_argument("--condition-map", type=Path)
        if command == "verify":
            options.add_argument("signers", type=Path)
            options.add_argument("--review", type=Path, nargs=3, action="append", required=True)
            options.add_argument("--verify-at")
    args = parser.parse_args()
    target = load_review_target(args.target)
    evidence = value_evidence(
        args.packet,
        args.cache,
        args.normal,
        args.hard,
        target,
        args.requirements,
        condition_map=args.condition_map,
    )
    if args.command == "notes":
        record = {"method": METHOD, "evidence": evidence, "assessment": ""}
        if len(canonical(record)) > MAX_NOTES_BYTES:
            raise ValueError("Value review notes exceed the verification byte limit")
    else:
        record = verify_reviews(
            args.packet,
            args.cache,
            target,
            evidence,
            args.signers,
            args.review,
            verify_at=args.verify_at,
        )
    result = write_json(args.output.parent, args.output.name, record)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
