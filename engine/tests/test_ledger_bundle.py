"""The portable bundle can be replayed independently of its live source ledger."""

import hashlib
import json
import sqlite3

import pytest
from test_evaluation_campaign import configured, saved_answer

from graybench import ledger_bundle
from graybench.identity import canonical
from graybench.ledger import StateError
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.provenance import source_manifest


def jsonl(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


@pytest.fixture
def populated(ledger, protocol, task):
    protocol, task, _ = configured(protocol, task)
    protocol = protocol.model_copy(update={"analysis_digest": source_manifest()["digest"]})
    complete = saved_answer(ledger, protocol, task)
    sample = ledger.samples(complete)[0]["id"]
    # Example historical evidence. Export should preserve its exact value and
    # retain the ledger's original unbound status.
    evidence = {"samples": ["11", "00", "11", "00"], "note": "ordered sample fixture"}
    ledger.judge(sample, protocol.judge_digest, "pass", evidence)
    incomplete = ledger.create_run(protocol)
    return protocol, complete, incomplete, evidence


def test_public_cli_bundles_live_wal_state_and_replays_with_external_anchor(
    ledger, populated, tmp_path, monkeypatch, capsys
):
    from graybench.cli import main

    protocol, complete, incomplete, evidence = populated
    source, folder = tmp_path / "ledger.sqlite", tmp_path / "bundle"
    assert (tmp_path / "ledger.sqlite-wal").stat().st_size > 0
    before = ledger.verify()
    monkeypatch.setattr("sys.argv", ["graybench", "ledger-bundle", str(source), str(folder)])
    main()
    export = json.loads(capsys.readouterr().out)
    assert ledger.verify() == before
    assert export["chain_head"] == before["chain_head"]
    assert (
        export["manifest_sha256"]
        == hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
    )
    assert {p.name for p in folder.iterdir()} == {
        "ledger.sqlite",
        "summaries.jsonl",
        "judgments.jsonl",
        "manifest.json",
    }
    summaries = {row["run_id"]: row for row in jsonl(folder / "summaries.jsonl")}
    assert set(summaries) == {complete, incomplete}
    assert summaries[complete] == ledger.summary(complete)
    assert summaries[complete]["pass_at_1"] == 1
    assert summaries[complete]["judgment_evidence_binding"]["legacy_unbound"] == 1
    assert summaries[incomplete]["pass_at_1"] is None
    judgments = jsonl(folder / "judgments.jsonl")
    assert len(judgments) == 1
    assert judgments[0]["run_id"] == complete and judgments[0]["evidence"] == evidence
    assert judgments[0]["outcome"] == "pass"

    # The source is still open and moves forward after the snapshot.
    ledger.create_run(protocol)
    assert ledger.verify()["chain_head"] != export["chain_head"]
    monkeypatch.setattr(
        "sys.argv",
        [
            "graybench",
            "ledger-bundle-verify",
            str(folder),
            "--expected-manifest-digest",
            export["manifest_sha256"],
        ],
    )
    main()
    check = json.loads(capsys.readouterr().out)
    assert check["chain_head"] == export["chain_head"]
    assert check["external_anchor"] == "matched_manifest_digest"
    assert check["runs"] == 2 and check["judgments"] == 1


@pytest.mark.parametrize("name", ["summaries.jsonl", "judgments.jsonl"])
def test_rehashed_projection_still_has_to_replay_from_ledger(ledger, populated, tmp_path, name):
    bundle = tmp_path / "bundle"
    export_ledger_bundle(tmp_path / "ledger.sqlite", bundle)
    records = jsonl(bundle / name)
    if name == "summaries.jsonl":
        records[0]["passes"] += 1
    else:
        records[0]["evidence"]["samples"] = list(reversed(records[0]["evidence"]["samples"]))
    raw = b"".join(canonical(row) + b"\n" for row in records)
    (bundle / name).write_bytes(raw)
    manifest_path = bundle / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files"][name] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    manifest_path.write_bytes(canonical(manifest))
    with pytest.raises(ValueError, match="projection"):
        verify_ledger_bundle(bundle)


def test_projection_replay_must_hash_the_bytes_it_reads(ledger, populated, tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    export_ledger_bundle(tmp_path / "ledger.sqlite", bundle)
    summary = bundle / "summaries.jsonl"
    original = summary.read_bytes()
    changed = original.replace(b'"passes":1', b'"passes":9')
    assert changed != original
    summary.write_bytes(changed)
    manifest_path = bundle / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files"][summary.name]["sha256"] = hashlib.sha256(changed).hexdigest()
    manifest_path.write_bytes(canonical(manifest))
    project = ledger_bundle._project

    def briefly_restore_projection(path, rows, *, replay):
        if path != summary:
            return project(path, rows, replay=replay)
        path.write_bytes(original)
        try:
            return project(path, rows, replay=replay)
        finally:
            path.write_bytes(changed)

    monkeypatch.setattr(ledger_bundle, "_project", briefly_restore_projection)
    with pytest.raises(ValueError, match="manifest differs from the verified replay"):
        verify_ledger_bundle(bundle)


def test_bundle_rejects_changes_wrong_anchor_sidecars_and_overwrite(ledger, populated, tmp_path):
    bundle = tmp_path / "bundle"
    export_ledger_bundle(tmp_path / "ledger.sqlite", bundle)
    manifest = (bundle / "manifest.json").read_bytes()
    with pytest.raises(FileExistsError):
        export_ledger_bundle(tmp_path / "ledger.sqlite", bundle)
    assert (bundle / "manifest.json").read_bytes() == manifest
    with pytest.raises(ValueError, match="anchor"):
        verify_ledger_bundle(bundle, expected_manifest_digest="0" * 64)
    (bundle / "ledger.sqlite-wal").write_bytes(b"untracked")
    with pytest.raises(ValueError, match="file roster"):
        verify_ledger_bundle(bundle)


def test_corrupt_source_leaves_no_complete_bundle(ledger, populated, tmp_path):
    ledger.db.execute("DROP TRIGGER immutable_events_UPDATE")
    ledger.db.execute("UPDATE events SET previous=? WHERE seq=1", ("e" * 64,))
    bundle = tmp_path / "failed"
    with pytest.raises(StateError, match="Event chain is corrupt"):
        export_ledger_bundle(tmp_path / "ledger.sqlite", bundle)
    assert not (bundle / "manifest.json").exists()
    with pytest.raises(ValueError, match="file roster"):
        verify_ledger_bundle(bundle)


def test_database_corruption_is_checked_even_after_file_rehash(ledger, populated, tmp_path):
    bundle = tmp_path / "bundle"
    export_ledger_bundle(tmp_path / "ledger.sqlite", bundle)
    with sqlite3.connect(bundle / "ledger.sqlite") as db:
        db.execute("DROP TRIGGER immutable_events_UPDATE")
        db.execute("UPDATE events SET previous=? WHERE seq=1", ("e" * 64,))
    db.close()
    raw = (bundle / "ledger.sqlite").read_bytes()
    manifest_path = bundle / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files"]["ledger.sqlite"] = {
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    manifest_path.write_bytes(canonical(manifest))
    with pytest.raises(StateError, match="Event chain is corrupt"):
        verify_ledger_bundle(bundle)
