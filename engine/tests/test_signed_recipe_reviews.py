"""Recipe reviews bind signed notes to current replayed oracle evidence."""

import importlib.util
from hashlib import sha256
from pathlib import Path

import pytest

from graybench.identity import canonical
from graybench.signed_admission_reviews import AdmissionReviewTarget


@pytest.fixture
def review_tool(monkeypatch):
    scripts = Path(__file__).resolve().parents[2] / "docs/reliability-evidence"
    monkeypatch.syspath_prepend(str(scripts))
    spec = importlib.util.spec_from_file_location(
        "review_recipe_oracles", scripts / "review_recipe_oracles.py"
    )
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool


def target(task):
    return AdmissionReviewTarget(
        bundle_manifest_sha256="1" * 64,
        audit_sha256="2" * 64,
        inventory_digest="3" * 64,
        inventory_source_digest="4" * 64,
        card_digests={task: "5" * 64},
    )


def test_binding_uses_replayed_coverage_and_selected_recipe(review_tool, tmp_path, monkeypatch):
    task = "normal/qiskitHumanEval/110"
    value = "normal/qiskitHumanEval/2"
    coverage = canonical(
        {
            "tasks": {
                task: {
                    "disposition": "pending_independent_review",
                    "condition": {"recipe": "clifford"},
                },
                value: {
                    "disposition": "pending_independent_review",
                    "condition": {"recipe": "protected-value-v1"},
                },
            }
        }
    )
    (tmp_path / "coverage.json").write_bytes(coverage)
    replay = {
        "source_digest": "4" * 64,
        "manifest_sha256": "1" * 64,
        "coverage_sha256": sha256(coverage).hexdigest(),
        "recipe_oracles_sha256": "6" * 64,
    }

    frozen = tmp_path / "frozen-conditions.json"

    def replay_packet(*_args, include_recipe_oracles, condition_map):
        assert include_recipe_oracles
        assert condition_map == frozen
        return replay

    monkeypatch.setattr(review_tool, "replay_packet", replay_packet)
    made = target(task)
    monkeypatch.setattr(review_tool, "make_review_target", lambda *_args: (made, {}))
    inputs = (tmp_path, tmp_path, tmp_path, tmp_path)
    binding = review_tool.recipe_evidence(*inputs, made, condition_map=frozen)
    assert binding["target_digest"] == made.digest
    assert binding["recipe_oracles_sha256"] == replay["recipe_oracles_sha256"]
    assert binding["task_keys"] == [task]
    substituted = made.model_copy(update={"bundle_manifest_sha256": "9" * 64})
    monkeypatch.setattr(review_tool, "make_review_target", lambda *_args: (substituted, {}))
    with pytest.raises(ValueError, match="manifest differs from the replayed packet"):
        review_tool.recipe_evidence(*inputs, substituted, condition_map=frozen)
    monkeypatch.setattr(review_tool, "make_review_target", lambda *_args: (made, {}))
    with pytest.raises(ValueError, match="recipe tasks"):
        review_tool.recipe_evidence(*inputs, target(value), condition_map=frozen)
    (tmp_path / "coverage.json").write_bytes(coverage + b" ")
    with pytest.raises(ValueError, match="coverage changed"):
        review_tool.recipe_evidence(*inputs, made, condition_map=frozen)


def test_unsigned_scope_edits_and_notes_races_are_rejected(review_tool, tmp_path, monkeypatch):
    binding = {"recipe_oracles_sha256": "7" * 64}
    note = tmp_path / "note.json"
    note.write_bytes(
        canonical(
            {
                "method": "recipe-review-notes-v1",
                "evidence": binding,
                "assessment": "Fixture assessment of the frozen recipe.",
            }
        )
    )
    args = ((tmp_path / "statement", note, tmp_path / "sig"),)
    frozen = tmp_path / "frozen-conditions.json"

    def recipe_evidence(*_args, condition_map):
        assert condition_map == frozen
        return binding

    monkeypatch.setattr(review_tool, "recipe_evidence", recipe_evidence)
    signed = {"reviews": [{"review_sha256": sha256(note.read_bytes()).hexdigest()}]}
    monkeypatch.setattr(review_tool, "verify_admission_reviews", lambda *_args, **_kwargs: signed)

    run_args = (
        tmp_path,
        tmp_path,
        tmp_path,
        tmp_path,
        target("hard/qiskitHumanEval/110"),
        tmp_path,
        args,
    )
    options = {"condition_map": frozen}
    assert review_tool.verify_recipe_reviews(*run_args, **options)["recipe_evidence"] == binding

    signed["reviews"][0]["review_sha256"] = "8" * 64
    with pytest.raises(ValueError, match="notes changed"):
        review_tool.verify_recipe_reviews(*run_args, **options)

    note.write_bytes(
        canonical(
            {
                "method": "recipe-review-notes-v1",
                "evidence": {"recipe_oracles_sha256": "9" * 64},
                "assessment": "A valid-looking signature over another oracle.",
            }
        )
    )
    with pytest.raises(ValueError, match="does not bind"):
        review_tool.verify_recipe_reviews(*run_args, **options)

    note.write_bytes(
        canonical(
            {
                "method": "recipe-review-notes-v1",
                "evidence": binding,
                "assessment": " ",
            }
        )
    )
    with pytest.raises(ValueError, match="does not bind"):
        review_tool.verify_recipe_reviews(*run_args, **options)


def test_replay_bounds_the_supplied_file_size(review_tool, tmp_path, monkeypatch):
    import build_current_admission_review as builder

    def tiny_packet(
        _cache,
        _normal,
        _hard,
        output,
        *,
        include_recipe_oracles,
        condition_map,
        recipe_schema_version,
    ):
        assert include_recipe_oracles
        assert condition_map is None
        assert recipe_schema_version == "1"
        output.mkdir()
        (output / "coverage.json").write_bytes(b"{}")
        (output / "report.json").write_bytes(b"{}")
        return {}

    monkeypatch.setattr(builder, "build", tiny_packet)
    packet = tmp_path / "packet"
    packet.mkdir()
    (packet / "coverage.json").write_bytes(b"{}")
    (packet / "report.json").write_bytes(b"{}")
    arguments = (tmp_path, tmp_path, tmp_path, packet)
    assert review_tool.replay_packet(*arguments, include_recipe_oracles=True)["files_verified"] == 2
    (packet / "coverage.json").write_bytes(b"{} ")
    with pytest.raises(ValueError, match="size limit"):
        review_tool.replay_packet(*arguments, include_recipe_oracles=True)
