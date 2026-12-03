"""Reconcile verified Protected controls and compare frozen judges across a revision."""

import argparse
import json
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from graybench.identity import canonical, identity

CHANGED = {f"{suite}/qiskitHumanEval/113" for suite in ("normal", "hard")}


@dataclass(frozen=True)
class Packet:
    inventory: dict
    coverage: dict
    recipes: dict
    values: list
    controls: dict
    report: dict


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def read(path, expected=None):
    content = path.read_bytes()
    if expected is not None:
        require(sha256(content).hexdigest() == expected, f"Digest differs for {path.name}")
    return json.loads(content)


def packet(root, expected_manifest):
    report = read(root / "report.json")
    manifest = read(root / "manifest.json", expected_manifest)
    require(report["manifest_sha256"] == expected_manifest, "Report refers to a different packet")
    inventory = read(root / "inventory.json", manifest["inventory"]["sha256"])
    audit = read(root / "audit.json", manifest["audit"]["sha256"])
    coverage = read(root / "coverage.json", report["coverage_sha256"])
    recipes = read(root / "private-recipe-oracles.json", report["recipe_oracles_sha256"])
    values = read(root / "private-cases.json", report["private_cases_sha256"])
    source = inventory["source_digest"]
    require(
        coverage["engine_source_digest"]
        == recipes["source_digest"]
        == values["source_digest"]
        == report["source_digest"]
        == source,
        "Packet source differs across artifacts",
    )
    require(audit["inventory_digest"] == identity(inventory), "Audit inventory differs")
    require(recipes["coverage_sha256"] == report["coverage_sha256"], "Recipe coverage differs")
    require(values["coverage_sha256"] == report["coverage_sha256"], "Value coverage differs")
    require(audit["publication_eligible"] is False, "Expected unsigned development evidence")
    referenced = {entry["sha256"] for entry in manifest["reviews"]}
    engine_by_log = {}
    for entry in audit["artifacts"]:
        digest = entry["file_sha256"]
        require(digest in referenced, "Audit cites a control log outside its manifest")
        engine_by_log[digest] = entry["source_digest"]
    controls = {}
    for task in audit["tasks"]:
        for row in task["controls"]:
            if engine_by_log[row["artifact_file_sha256"]] != source:
                continue
            require(
                row["declared_frozen_judge_matches_card"] and row["actual"] == row["expected"],
                f"Unbound or unexpected outcome for {row['case_key']}",
            )
            merge(controls, {row["case_key"]: row})
    return Packet(inventory, coverage, recipes["tasks"], values["tasks"], controls, report)


def merge(destination, items):
    count = 0
    for key, value in items.items():
        if key in destination:
            require(destination[key] == value, f"Conflicting saved evidence for {key}")
            count += 1
        destination[key] = value
    return count


def notes(path, expected, kind):
    record = read(path, expected)
    require(record["assessment"] == "", "Expected unsigned notes")
    data = record["evidence"]
    return data["tasks"] if kind == "value" else data["requirements"]["tasks"]


def compare_packets(previous, revised):
    before, after = previous.coverage["tasks"], revised.coverage["tasks"]
    require(before.keys() == after.keys() and len(before) == 302, "Pinned task roster changed")
    expected = {"protected_task_digest", "judge_digest", "condition"}
    for key in before:
        require(before[key].keys() == after[key].keys(), f"Coverage schema changed for {key}")
        changed = {field for field in before[key] if before[key][field] != after[key][field]}
        want = (
            expected if key in CHANGED else {"judge_digest"} if key in previous.recipes else set()
        )
        require(changed == want, f"Unexpected coverage change for {key}: {sorted(changed)}")
    require(
        previous.values == revised.values, "A structured-value judge, call or requirement changed"
    )
    old_recipes, new_recipes = previous.recipes, revised.recipes
    require(old_recipes.keys() == new_recipes.keys(), "Recipe roster changed")

    sources = [record.inventory["source_digest"] for record in (previous, revised)]
    files = None
    projections = {}
    for key, first in old_recipes.items():
        second = new_recipes[key]
        left, right = first["judge_manifest"], second["judge_manifest"]
        for manifest, source in zip((left, right), sources, strict=True):
            stamp = manifest["source"]
            require(
                stamp["digest"] == source == identity(stamp["files"]), "Recipe source stamp differs"
            )
        pair = (left["source"]["files"], right["source"]["files"])
        require(files is None or files == pair, "Recipe manifests disagree about engine files")
        files = pair
        require(
            identity(left) == before[key]["judge_digest"] == first["judge_digest"]
            and identity(right) == after[key]["judge_digest"] == second["judge_digest"],
            f"Judge identity differs for {key}",
        )
        if key in CHANGED:
            require(
                first["trusted_payload"] != second["trusted_payload"],
                f"Task 113 checker missing for {key}",
            )
            require(left["track"] == "qhe113-barrier-metrics-v1", f"Wrong legacy recipe for {key}")
            require(
                right["track"] == "qhe113-barrier-metrics-graph-v2", f"Wrong graph recipe for {key}"
            )
            continue
        require(
            first["trusted_payload"] == second["trusted_payload"],
            f"Trusted input changed for {key}",
        )
        before_projection = {name: value for name, value in left.items() if name != "source"}
        after_projection = {name: value for name, value in right.items() if name != "source"}
        require(before_projection == after_projection, f"Judge behavior manifest changed for {key}")
        projections[key] = identity(
            {"manifest": before_projection, "payload": first["trusted_payload"]}
        )

    left, right = files
    require(left.keys() == right.keys(), "Engine file roster changed")
    changed_source_files = sorted(key for key in left if left[key] != right[key])
    require(
        changed_source_files == ["evaluation_recipes.py", "oracle_review.py"],
        "Transition differs from the Task 113 engine change",
    )
    return {
        "changed_recipe_cards": sorted(CHANGED),
        "unchanged_recipe_execution_projections": len(projections),
        "recipe_projection_digest": identity(projections),
        "identical_value_cards": len(previous.values),
        "value_judge_and_cases_sha256": identity(previous.values),
        "pinned_public_task_records": len(before),
        "changed_engine_package_files": changed_source_files,
    }


def reconcile(breadth, values, revised, current, current_notes):
    base = read(breadth / "coverage-receipt.json")
    expansion = breadth / "recipe-note-expansion"
    extension = read(expansion / "receipt.json")
    value = read(values / "combined-coverage-receipt.json")
    witnesses = read(values / "value-witness-receipt.json")
    recipe = read(revised / "supplement.json")
    latest = read(current_notes / "notes-receipt.json")
    old = packet(breadth / "packet", base["packet_manifest_sha256"])
    value_packet = packet(values / "packet", value["value_packet_manifest_sha256"])
    recipe_packet = packet(revised / "packet", recipe["packet_manifest_sha256"])
    new = packet(current, latest["packet_manifest_sha256"])
    require(
        old.inventory == value_packet.inventory == recipe_packet.inventory,
        "Predecessor inventories are different",
    )
    require(
        extension["packet_manifest_sha256"] == base["packet_manifest_sha256"],
        "Expansion packet differs",
    )

    prior = dict(old.controls)
    overlap = merge(prior, value_packet.controls)
    require(overlap == value["common_controls_counted_once"], "Structured-value overlap differs")
    require(len(prior) == value["combined_controls"], "Combined value-control total differs")
    require(
        merge(prior, recipe_packet.controls) == 0, "Unexpected overlap in revised recipe controls"
    )

    old_notes = {}
    for kind in ("recipes", "findings", "values"):
        digest = base["notes"][kind]["notes_sha256"]
        note_type = "value" if kind == "values" else "recipe"
        require(
            merge(old_notes, notes(breadth / f"{kind}-notes.json", digest, note_type)) == 0,
            "Overlapping breadth notes",
        )
    require(
        merge(old_notes, notes(expansion / "notes.json", extension["notes_sha256"], "recipe")) == 0,
        "Overlapping expansion notes",
    )
    merge(old_notes, notes(values / "value-notes.json", witnesses["notes_sha256"], "value"))
    require(len(old_notes) == value["combined_unsigned_note_cards"], "Combined value notes differ")
    require(
        merge(old_notes, notes(revised / "notes.json", recipe["notes_sha256"], "recipe")) == 0,
        "Overlapping revised recipe notes",
    )
    new_notes = notes(current_notes / "notes.json", latest["notes_sha256"], "recipe")
    require(set(new_notes) == CHANGED, "New notes must describe both Task 113 cards")

    execution = compare_packets(old, new)
    counts = Counter(item["task_key"] for item in prior.values())
    current_counts = Counter(item["task_key"] for item in new.controls.values())
    require(set(counts) == set(old_notes), "Predecessor controls and notes cover different cards")
    require(
        set(current_counts) == CHANGED,
        "New execution coverage differs from the revised Task 113 cards",
    )
    require(sum(current_counts.values()) == latest["controls"], "New control count differs")
    require(
        sum(map(len, new_notes.values())) == latest["requirement_links"], "New clause count differs"
    )

    inventory = new.inventory
    worklist = []
    for card in inventory["cards"]:
        if card["external_service"]:
            continue
        key = card["source_key"]
        worklist.append(
            {
                "card": key,
                "known_findings": len(card["known_findings"]),
                "predecessor_controls": counts[key],
                "predecessor_requirement_links": len(old_notes.get(key, ())),
                "predecessor_execution_inputs_match": key not in CHANGED,
                "current_source_controls": current_counts[key],
                "current_source_requirement_links": len(new_notes.get(key, ())),
                "independent_review_complete": bool(card["reviews"]),
            }
        )
    require(
        len(worklist) == 286 and not any(row["independent_review_complete"] for row in worklist),
        "Unexpected offline roster or review state",
    )

    receipt = {
        "schema": "graybench_protected_task113_transition_evidence_v1",
        "predecessor_source": old.inventory["source_digest"],
        "current_source": new.inventory["source_digest"],
        "predecessor_inventory": identity(old.inventory),
        "current_inventory": identity(new.inventory),
        "packet_manifest_sha256": {
            name: data.report["manifest_sha256"]
            for name, data in (
                ("breadth", old),
                ("values", value_packet),
                ("recipe_supplement", recipe_packet),
                ("current", new),
            )
        },
        "qualification": execution,
        "overlapping_controls_counted_once": overlap,
        "predecessor_controls": len(prior),
        "predecessor_controlled_cards": len(counts),
        "predecessor_unsigned_requirement_links": sum(map(len, old_notes.values())),
        "predecessor_controls_with_matching_inputs": sum(
            n for k, n in counts.items() if k not in CHANGED
        ),
        "predecessor_controlled_cards_with_matching_inputs": len(counts.keys() - CHANGED),
        "predecessor_controls_superseded_for_task113": sum(counts[k] for k in CHANGED),
        "current_task113_controls": len(new.controls),
        "current_task113_requirement_links": sum(map(len, new_notes.values())),
        "offline_cards": len(worklist),
        "cards_without_control_evidence_in_either_inventory": sum(
            not row["predecessor_controls"] and not row["current_source_controls"]
            for row in worklist
        ),
        "cards_without_controls_and_with_known_findings": sum(
            not row["predecessor_controls"]
            and not row["current_source_controls"]
            and row["known_findings"] > 0
            for row in worklist
        ),
        "independent_reviews": 0,
        "worklist_sha256": sha256(canonical(worklist)).hexdigest(),
        "provider_requests": 0,
        "candidate_executions": 0,
        "publication_eligible": False,
    }
    return receipt, worklist


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("breadth", "values", "revised", "current", "current_notes", "out"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    receipt, worklist = reconcile(
        args.breadth, args.values, args.revised, args.current, args.current_notes
    )
    for name, value in (("receipt.json", receipt), ("worklist.json", worklist)):
        path = args.out / name
        expected = canonical(value)
        if args.check:
            require(path.read_bytes() == expected, f"Saved {name} differs")
        else:
            with path.open("xb") as stream:
                stream.write(expected)
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
