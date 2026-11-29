"""Bind signed task reviews to a replayed private Protected recipe packet."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from build_current_admission_review import replay_packet, write_json
from graybench.binary_comparison import load_binary_json
from graybench.bundle_signature import read_regular_file
from graybench.signed_admission_reviews import (
    MAX_NOTES_BYTES,
    load_review_target,
    make_review_target,
    verify_admission_reviews,
)

NOTES_METHOD = "recipe-review-notes-v1"
COVERAGE_LIMIT = 16 * 1024 * 1024


def recipe_evidence(packet, cache, normal, hard, target, *, condition_map=None):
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
    return {
        "target_digest": target.digest,
        "source_digest": report["source_digest"],
        "coverage_sha256": report["coverage_sha256"],
        "recipe_oracles_sha256": report["recipe_oracles_sha256"],
        "task_keys": sorted(target.card_digests),
    }


def verify_recipe_reviews(
    packet, cache, normal, hard, target, policy, reviews, *, verify_at=None, condition_map=None
):
    evidence = recipe_evidence(packet, cache, normal, hard, target, condition_map=condition_map)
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
        if command == "verify":
            options.add_argument("signers", type=Path)
            options.add_argument("--review", type=Path, nargs=3, action="append", required=True)
            options.add_argument("--verify-at")
    args = parser.parse_args()
    target = load_review_target(args.target)
    scope = (args.packet, args.cache, args.normal, args.hard, target)
    if args.command == "notes":
        evidence = recipe_evidence(*scope, condition_map=args.condition_map)
        record = {"method": NOTES_METHOD, "evidence": evidence, "assessment": ""}
    else:
        record = verify_recipe_reviews(
            *scope,
            args.signers,
            args.review,
            verify_at=args.verify_at,
            condition_map=args.condition_map,
        )
    output = write_json(args.output.parent, args.output.name, record)
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
