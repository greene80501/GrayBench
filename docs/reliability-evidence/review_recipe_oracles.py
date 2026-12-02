"""Bind signed task reviews to a replayed private Protected recipe packet."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from build_current_admission_review import RECIPE_ORACLES_FILE, replay_packet, write_json
from pydantic import Field, model_validator

from graybench.binary_comparison import load_binary_json
from graybench.bundle_signature import read_regular_file
from graybench.contracts import Contract
from graybench.identity import canonical, identity
from graybench.oracle_review import inspect_oracle_review
from graybench.signed_admission_reviews import (
    MAX_NOTES_BYTES,
    load_review_target,
    make_review_target,
    verify_admission_reviews,
)
from graybench.task_admission import RequirementEvidence

NOTES_METHOD = "recipe-review-notes-v1"
COVERAGE_LIMIT = 16 * 1024 * 1024
RECIPE_LIMIT = 64 * 1024 * 1024
REQUIREMENTS_LIMIT = 4 * 1024 * 1024

ControlName = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")]
FindingDigest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
RequirementNames = Annotated[tuple[ControlName, ...], Field(min_length=1)]


class RequirementWitnesses(Contract):
    requirement_id: ControlName
    public_clause: str = Field(min_length=1)
    alternatives: tuple[ControlName, ...] = Field(min_length=1)
    mutants: tuple[ControlName, ...] = Field(min_length=1)


class RecipeRequirementMap(Contract):
    schema_version: Literal["1", "2"]
    tasks: dict[str, Annotated[tuple[RequirementWitnesses, ...], Field(min_length=1)]]
    finding_requirements: dict[str, dict[FindingDigest, RequirementNames]] | None = None

    @model_validator(mode="after")
    def validate_finding_scope(self):
        if self.schema_version == "1":
            if "finding_requirements" in self.model_fields_set:
                raise ValueError("Finding requirements need a schema 2 map")
        elif self.finding_requirements is None or set(self.finding_requirements) != set(self.tasks):
            raise ValueError("Finding requirements must cover the selected recipe cards")
        return self


def bind_known_findings(finding_requirements, coverage, bound_requirements):
    by_task = {}
    for task, links in sorted(finding_requirements.items()):
        frozen = {
            sha256(finding.encode("utf-8")).hexdigest(): finding
            for finding in coverage[task]["known_findings"]
        }
        if set(links) != set(frozen):
            raise ValueError(f"Finding links must cover the frozen known findings for {task}")
        requirements = {item["requirement_id"] for item in bound_requirements[task]}
        by_task[task] = {}
        for digest, names in sorted(links.items()):
            if len(set(names)) != len(names) or set(names) - requirements:
                raise ValueError(
                    f"Finding links must cite distinct verified requirements for {task}"
                )
            by_task[task][digest] = {"finding": frozen[digest], "requirement_ids": sorted(names)}
    return by_task


def bind_recipe_requirements(packet, cache, coverage, selected, report, requirements, control_log):
    schema = report.get("recipe_oracles_schema_version")
    if schema not in ("2", "3"):
        raise ValueError("Requirement evidence needs frozen schema 2 or 3 recipe cards")
    recipe_bytes = read_regular_file(
        packet / RECIPE_ORACLES_FILE, limit=RECIPE_LIMIT, label="Private recipe oracles"
    )
    if sha256(recipe_bytes).hexdigest() != report["recipe_oracles_sha256"]:
        raise ValueError("Private recipe oracles changed after replay")
    recipe_packet = load_binary_json(recipe_bytes)
    if (
        recipe_packet["schema_version"] != schema
        or recipe_packet["source_digest"] != report["source_digest"]
    ):
        raise ValueError("Private recipes differ from the frozen packet version or source")
    recipes = recipe_packet["tasks"]
    raw = read_regular_file(requirements, limit=REQUIREMENTS_LIMIT, label="Recipe requirement map")
    mapping = RecipeRequirementMap.model_validate_json(canonical(load_binary_json(raw)))
    if set(mapping.tasks) != set(selected):
        raise ValueError("Requirement map must cover the frozen target's selected recipe cards")
    paths = (control_log,) if isinstance(control_log, Path) else control_log
    if not paths:
        raise ValueError("Supply at least one isolated control log")
    cited = {
        f"{task}/{name}"
        for task, witnesses in mapping.tasks.items()
        for witness in witnesses
        for name in witness.alternatives + witness.mutants
    }
    controls = {}
    log_digests = set()
    for path in paths:
        inspected = inspect_oracle_review(path, cache)
        if inspected["source_digest"] != report["source_digest"]:
            raise ValueError("Control log differs from the frozen engine source")
        log_digests.add(inspected["file_sha256"])
        for item in inspected["controls"]:
            key = item["case_key"]
            if key in cited and controls.setdefault(key, item) != item:
                raise ValueError(f"Conflicting records for frozen recipe control {key}")

    def case_digest(task, name, expected):
        case_key = f"{task}/{name}"
        found = controls.get(case_key)
        row = coverage[task]
        if (
            found is None
            or found["task_key"] != task
            or not found["judge_manifest_verified"]
            or not found["judge_predeclared"]
            or found["judge_digest"] != row["judge_digest"]
            or found["public_contract_digest"] != row["protected_public_digest"]
            or (
                schema == "3"
                and found["judge_track"] != recipes[task]["judge_manifest"].get("track")
            )
            or found["expected"] != expected
            or found["actual"] != expected
        ):
            raise ValueError(
                f"No matching recorded {expected} for frozen recipe control {case_key}"
            )
        return found["case_digest"]

    by_task = {}
    for task, witnesses in sorted(mapping.tasks.items()):
        recipe = recipes[task]
        manifest = recipe["judge_manifest"]
        if not identity(manifest) == recipe["judge_digest"] == coverage[task]["judge_digest"]:
            raise ValueError(f"Frozen recipe judge differs for {task}")
        if len({item.requirement_id for item in witnesses}) != len(witnesses):
            raise ValueError(f"Duplicate requirement for {task}")
        payload = recipe["trusted_payload"]
        oracle = identity(manifest if payload is None else payload)
        result = []
        for item in witnesses:
            if (
                not item.public_clause.strip()
                or item.public_clause not in coverage[task]["protected_public"]["prompt"]
            ):
                raise ValueError(f"Clause is missing from the public prompt for {task}")
            linked = RequirementEvidence(
                requirement_id=item.requirement_id,
                public_clause=item.public_clause,
                oracle_case_digests=(oracle,),
                independent_alternative_digests=tuple(
                    case_digest(task, name, "pass") for name in item.alternatives
                ),
                wrong_mutant_digests=tuple(
                    case_digest(task, name, "fail") for name in item.mutants
                ),
            )
            result.append(linked.model_dump(mode="json"))
        by_task[task] = result
    logs = sorted(log_digests)
    log_binding = (
        {"control_log_sha256": logs[0]} if len(logs) == 1 else {"control_log_sha256s": logs}
    )
    result = {"requirements_sha256": sha256(raw).hexdigest(), **log_binding, "tasks": by_task}
    if mapping.finding_requirements is not None:
        result["finding_evidence"] = bind_known_findings(
            mapping.finding_requirements, coverage, by_task
        )
    return result


def recipe_evidence(
    packet, cache, normal, hard, target, *, condition_map=None, requirements=None, control_log=None
):
    if (requirements is None) != (control_log is None):
        raise ValueError("Supply both the requirement map and the isolated control log")
    if target.oracle_case_roster_sha256 is not None:
        raise ValueError("Use a target selecting only recipe tasks")
    report = replay_packet(
        cache, normal, hard, packet, include_recipe_oracles=True, condition_map=condition_map
    )
    if report["source_digest"] != target.inventory_source_digest:
        raise ValueError("The recipe packet and review target use different engine sources")
    if report["manifest_sha256"] != target.bundle_manifest_sha256:
        raise ValueError("The review target manifest differs from the replayed packet")
    coverage_bytes = read_regular_file(
        packet / "coverage.json", limit=COVERAGE_LIMIT, label="Recipe review coverage"
    )
    if sha256(coverage_bytes).hexdigest() != report["coverage_sha256"]:
        raise ValueError("Recipe review coverage changed after replay")
    coverage = load_binary_json(coverage_bytes)["tasks"]
    recipes = {
        key
        for key, row in coverage.items()
        if row["disposition"] == "pending_independent_review"
        and row["condition"]["recipe"] != "protected-value-v1"
    }
    if set(target.card_digests) - recipes:
        raise ValueError("Use a target selecting only recipe tasks")
    rebound, _ = make_review_target(packet, cache, target.card_digests)
    if target != rebound:
        raise ValueError("The selected review target differs from the verified admission bundle")
    evidence = {
        "target_digest": target.digest,
        "source_digest": report["source_digest"],
        "coverage_sha256": report["coverage_sha256"],
        "recipe_oracles_sha256": report["recipe_oracles_sha256"],
        "task_keys": sorted(target.card_digests),
    }
    if requirements is not None:
        evidence["requirements"] = bind_recipe_requirements(
            packet, cache, coverage, target.card_digests, report, requirements, control_log
        )
    return evidence


def verify_recipe_reviews(
    packet,
    cache,
    normal,
    hard,
    target,
    policy,
    reviews,
    *,
    verify_at=None,
    condition_map=None,
    requirements=None,
    control_log=None,
):
    evidence = recipe_evidence(
        packet,
        cache,
        normal,
        hard,
        target,
        condition_map=condition_map,
        requirements=requirements,
        control_log=control_log,
    )
    digests = []
    for _, notes, _ in reviews:
        raw = read_regular_file(notes, limit=MAX_NOTES_BYTES, label="Recipe review notes")
        parsed = load_binary_json(raw)
        if (
            not isinstance(parsed, dict)
            or set(parsed) != {"method", "evidence", "assessment"}
            or parsed["method"] != NOTES_METHOD
            or parsed["evidence"] != evidence
            or not isinstance(parsed["assessment"], str)
            or not parsed["assessment"].strip()
        ):
            raise ValueError("Signed recipe assessment does not bind the replayed evidence")
        digests.append(sha256(raw).hexdigest())
    result = verify_admission_reviews(target, packet, cache, policy, reviews, verify_at=verify_at)
    if sorted(digests) != sorted(item["review_sha256"] for item in result["reviews"]):
        raise ValueError("Recipe review notes changed during verification")
    return {**result, "recipe_evidence": evidence}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("notes", "verify"):
        options = commands.add_parser(command)
        for name in ("packet", "cache", "normal", "hard", "target", "output"):
            options.add_argument(name, type=Path)
        options.add_argument(
            "--condition-map", type=Path, help="Condition map used to build the packet"
        )
        options.add_argument(
            "--requirements", type=Path, help="Map from public clauses to controls"
        )
        options.add_argument(
            "--control-log", type=Path, action="append", help="Isolated verdict log (repeatable)"
        )
        if command == "verify":
            options.add_argument("signers", type=Path)
            options.add_argument("--review", type=Path, nargs=3, action="append", required=True)
            options.add_argument("--verify-at")
    args = parser.parse_args()
    target = load_review_target(args.target)
    scope = (args.packet, args.cache, args.normal, args.hard, target)
    evidence_options = {
        "condition_map": args.condition_map,
        "requirements": args.requirements,
        "control_log": args.control_log,
    }
    if args.command == "notes":
        evidence = recipe_evidence(*scope, **evidence_options)
        record = {"method": NOTES_METHOD, "evidence": evidence, "assessment": ""}
        if len(canonical(record)) > MAX_NOTES_BYTES:
            raise ValueError("Recipe review notes exceed the verification byte limit")
    else:
        record = verify_recipe_reviews(
            *scope,
            args.signers,
            args.review,
            verify_at=args.verify_at,
            **evidence_options,
        )
    output = write_json(args.output.parent, args.output.name, record)
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
