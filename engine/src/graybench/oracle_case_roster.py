"""Verify an archived private-call packet against its exact admission cards."""

import hashlib
import json
from pathlib import Path

from graybench.bundle_signature import read_regular_file
from graybench.identity import canonical, identity
from graybench.protected_value_contract import ValueCall
from graybench.task_admission import TRACK

SCOPE = "private call inventory for independent review; semantic adequacy unverified"


def _verified_case_count(row, card):
    manifest = row.get("judge_manifest")
    if (
        type(manifest) is not dict
        or card.public_contract_digest is None
        or identity(manifest) != card.protected_judge_digest
        or row.get("protected_judge_digest") != card.protected_judge_digest
        or manifest.get("track") != TRACK
        or row.get("public_contract_digest") != card.public_contract_digest
        or manifest.get("public_contract_digest") != card.public_contract_digest
        or row.get("source_task_digest") != card.source_task_digest
        or manifest.get("source_task_digest") != card.source_task_digest
    ):
        raise ValueError(f"Oracle roster judge binding differs for {card.source_key}")
    clauses = [
        {"requirement_id": item.requirement_id, "public_clause": item.public_clause}
        for item in card.requirements
    ]
    if row.get("requirements") != clauses or row.get("requirement_case_links") != []:
        raise ValueError(f"Oracle roster requirements differ for {card.source_key}")
    cases = row.get("cases")
    if type(cases) is not list or not cases:
        raise ValueError(f"Oracle roster has no private cases for {card.source_key}")
    ordered = []
    for record in cases:
        if (
            type(record) is not dict
            or record.keys() != {"case_id", "call", "digest"}
            or type(record["case_id"]) is not str
            or not record["case_id"]
        ):
            raise ValueError(f"Invalid oracle roster case for {card.source_key}")
        call = ValueCall.model_validate_json(canonical(record["call"]))
        case = {"case_id": record["case_id"], "call": call.model_dump(mode="json")}
        if record["call"] != case["call"] or record["digest"] != identity(case):
            raise ValueError(f"Oracle roster case digest differs for {card.source_key}")
        ordered.append(case)
    ids = [case["case_id"] for case in ordered]
    if (
        identity(ordered) != manifest.get("private_case_digest")
        or len(set(ids)) != len(ids)
        or ("case_ids" in manifest and manifest["case_ids"] != ids)
        or (
            "case_call_digests" in manifest
            and manifest["case_call_digests"] != [identity(case["call"]) for case in ordered]
        )
    ):
        raise ValueError(f"Oracle roster differs from the frozen case order for {card.source_key}")
    return len(cases)


def verify_oracle_roster(path: Path, inventory, inventory_sha256, task_keys):
    raw = read_regular_file(path, limit=32 * 1024 * 1024, label="Private oracle case roster")
    roster = json.loads(raw)
    if (
        type(roster) is not dict
        or canonical(roster) != raw
        or roster.get("schema_version") != "1"
        or roster.get("scope") != SCOPE
        or roster.get("admission_inventory_sha256") != inventory_sha256
        or roster.get("source_digest") != inventory.source_digest
        or roster.get("publication_eligible") is not False
        or roster.get("independent_review") is not False
        or type(roster.get("tasks")) is not list
    ):
        raise ValueError("Oracle roster differs from the verified inventory or archived source")
    cards = {card.source_key: card for card in inventory.cards}
    checked = {}
    for row in roster["tasks"]:
        if type(row) is not dict or type(row.get("source_key")) is not str:
            raise ValueError("Invalid oracle roster task record")
        key = row["source_key"]
        if key not in cards or key in checked:
            raise ValueError("Oracle roster contains an unknown or duplicate task")
        checked[key] = _verified_case_count(row, cards[key])
    if set(task_keys) - checked.keys():
        raise ValueError("Oracle roster does not cover all selected task cards")
    return hashlib.sha256(raw).hexdigest(), {key: checked[key] for key in task_keys}
