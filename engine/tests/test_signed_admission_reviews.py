import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from test_admission_bundle import _bundle
from test_admission_bundle import cache as cache

from graybench.cli import main
from graybench.identity import canonical, identity

NAMESPACE = "graybench-task-review-v1@github.com"
NORMAL = "normal/qiskitHumanEval/2"
HARD = "hard/qiskitHumanEval/2"


@pytest.fixture
def signed_review(cache, tmp_path, monkeypatch, capsys):
    executable = shutil.which("ssh-keygen")
    if executable is None:
        pytest.skip("OpenSSH is required to exercise real detached signatures")
    bundle, _ = _bundle(tmp_path, cache)
    target, allowed = (tmp_path / name for name in ("target.json", "allowed-signers"))

    def invoke(command, *values):
        monkeypatch.setattr(sys, "argv", ["graybench", command, *map(str, values)])
        main()
        return json.loads(capsys.readouterr().out)

    def plan(tasks=(NORMAL, HARD)):
        args = [argument for task in tasks for argument in ("--task", task)]
        return invoke("admission-review-target", bundle, cache, target, *args)

    def key(name):
        private = tmp_path / name
        subprocess.run(
            [executable, "-q", "-t", "ed25519", "-N", "", "-f", str(private)],
            capture_output=True,
            timeout=15,
            check=True,
        )
        return private

    def trust(rows, *, valid_before=None):
        option = b"" if valid_before is None else f' valid-before="{valid_before}"'.encode()
        allowed.write_bytes(
            b"".join(
                principal.encode()
                + option
                + b" "
                + b" ".join(private.with_suffix(".pub").read_bytes().split()[:2])
                + b"\n"
                for principal, private in rows
            )
        )

    def review(principal, private, *, decision="approve", namespace=NAMESPACE):
        statement = tmp_path / f"{principal}.json"
        notes = tmp_path / f"{principal}.md"
        signature = tmp_path / f"{principal}.sig"
        notes.write_bytes(f"Fixture review from {principal}\n".encode())
        result = invoke("admission-review-statement", target, principal, decision, notes, statement)
        assert result["review_sha256"] == hashlib.sha256(notes.read_bytes()).hexdigest()
        result = subprocess.run(
            [executable, "-Y", "sign", "-f", str(private), "-n", namespace],
            input=statement.read_bytes(),
            capture_output=True,
            check=True,
            timeout=15,
        )
        signature.write_bytes(result.stdout)
        return statement, notes, signature

    def verify(*reviews, verify_at=None):
        args = [element for paths in reviews for element in ("--review", *paths)]
        if verify_at is not None:
            args.extend(("--verify-at", verify_at))
        return invoke("admission-review-verify", target, bundle, cache, allowed, *args)

    return plan, key, trust, review, verify, target


def test_two_signed_reviews_bind_exact_bundle_and_never_enable_publication(signed_review):
    plan, key, trust, review, verify, target = signed_review
    result = plan()
    target_record = json.loads(target.read_bytes())
    assert result["tasks"] == 2
    assert set(target_record["card_digests"]) == {NORMAL, HARD}
    first, second = key("key-ada"), key("key-sam")
    trust([("ada", first), ("sam", second)])
    left, right = review("ada", first), review("sam", second)
    partial = verify(left)
    assert partial["review_status"] == "awaiting_approvals"
    released = verify(right, left)
    assert released["review_status"] == "two_approval_signatures_verified"
    assert released["publication_eligible"] is False
    assert len({item["signing_key_fingerprint"] for item in released["reviews"]}) == 2
    assert [item["signer"] for item in released["reviews"]] == ["ada", "sam"]
    assert len(released["cards_missing_contract_or_judge"]) == 2
    with pytest.raises(ValueError, match="distinct principals"):
        verify(left, left)
    trust([("ada", second), ("sam", second)])
    with pytest.raises(ValueError, match="signature did not verify"):
        verify(left)
    trust([("ada", first), ("sam", second)])

    # Detached notes and roster changes each invalidate the recorded binding.
    original_statement = left[0].read_bytes()
    modified_statement = {**json.loads(original_statement), "decision": "reject"}
    left[0].write_bytes(canonical(modified_statement))
    with pytest.raises(ValueError, match="signature did not verify"):
        verify(left)
    left[0].write_bytes(original_statement)
    original_notes = left[1].read_bytes()
    left[1].write_bytes(b"Different document")
    with pytest.raises(ValueError, match="review notes"):
        verify(left)
    left[1].write_bytes(original_notes)
    target.write_bytes(canonical({**target_record, "card_digests": {NORMAL: "b" * 64}}))
    with pytest.raises(ValueError, match="review target"):
        verify(left)


def test_aliases_do_not_count_as_independent_keys(signed_review):
    plan, key, trust, review, verify, _ = signed_review
    plan()
    private = key("same-key")
    trust([("ada", private), ("same-key-alias", private)])
    with pytest.raises(ValueError, match="distinct signing keys"):
        verify(review("ada", private), review("same-key-alias", private))


def test_rejected_or_wrong_namespace_review_cannot_be_reported_as_two_approvals(signed_review):
    plan, key, trust, review, verify, _ = signed_review
    plan()
    first, second = key("adakey"), key("samkey")
    trust([("ada", first), ("sam", second), ("other", second)])
    left = review("ada", first)
    assert verify(left, review("sam", second, decision="reject"))["review_status"] == (
        "rejection_recorded"
    )
    wrong = review("other", second, namespace="graybench-ledger-bundle-v1@github.com")
    with pytest.raises(ValueError, match="signature did not verify"):
        verify(left, wrong)


def test_historical_policy_check_records_operator_selected_time(signed_review):
    plan, key, trust, review, verify, _ = signed_review
    plan()
    private = key("historic-fixture")
    trust([("ada", private)], valid_before="20200101000000Z")
    signed = review("ada", private)
    with pytest.raises(ValueError, match="signature did not verify"):
        verify(signed)
    historical = verify(signed, verify_at="20191231235959Z")
    assert historical["policy_verification_time_utc"] == "20191231235959Z"
    assert historical["policy_verification_time_source"] == "operator_supplied"
    assert historical["review_status"] == "awaiting_approvals"


def test_actual_private_case_roster_is_frozen_and_replayed(tmp_path):
    from graybench.oracle_case_roster import verify_oracle_roster
    from graybench.signed_admission_reviews import make_review_target, verify_admission_reviews
    from graybench.task_admission import AdmissionInventory

    cached = os.environ.get("GRAYBENCH_TEST_CACHE")
    if not cached:
        pytest.skip("Exact pinned cache required")
    artifacts = Path(__file__).resolve().parents[2] / "docs/reliability-evidence/artifacts"
    bundle = artifacts / "admission-current-controls-2026-10-06-v2"
    roster = artifacts / "oracle-case-roster-2026-10-06-v2.json"
    tasks = (NORMAL, HARD)
    target, report = make_review_target(bundle, Path(cached), tasks, oracle_roster=roster)
    assert target.oracle_case_roster_sha256 == hashlib.sha256(roster.read_bytes()).hexdigest()
    assert report["oracle_cases_by_task"] == {NORMAL: 1, HARD: 1}
    assert not report["publication_eligible"]
    with pytest.raises(ValueError, match="private oracle roster bound"):
        verify_admission_reviews(target, bundle, Path(cached), tmp_path / "policy", ())

    modified = json.loads(roster.read_bytes())
    case = next(row["cases"][0] for row in modified["tasks"] if row["source_key"] == NORMAL)
    case["call"]["args"] = [1]
    case["digest"] = identity({key: value for key, value in case.items() if key != "digest"})
    drifted = tmp_path / "changed-roster.json"
    drifted.write_bytes(canonical(modified))
    with pytest.raises(ValueError, match="frozen case order"):
        make_review_target(bundle, Path(cached), tasks, oracle_roster=drifted)

    edited = json.loads(roster.read_bytes())
    row = next(item for item in edited["tasks"] if item["source_key"] == NORMAL)
    row.pop("public_contract_digest")
    row["judge_manifest"].pop("public_contract_digest")
    row["protected_judge_digest"] = identity(row["judge_manifest"])
    inventory = AdmissionInventory.model_validate_json((bundle / "inventory.json").read_bytes())
    cards = tuple(
        card.model_copy(
            update={
                "public_contract_digest": None,
                "protected_judge_digest": row["protected_judge_digest"],
            }
        )
        if card.source_key == NORMAL
        else card
        for card in inventory.cards
    )
    unbound = inventory.model_copy(update={"cards": cards})
    digest = unbound.digest
    edited["admission_inventory_sha256"] = digest
    edited["tasks"] = [row]
    drifted.write_bytes(canonical(edited))
    with pytest.raises(ValueError, match="judge binding"):
        verify_oracle_roster(drifted, unbound, digest, (NORMAL,))
