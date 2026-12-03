"""Recipe reviews bind signed notes to current replayed oracle evidence."""

import importlib.util
from hashlib import sha256
from pathlib import Path

import pytest

from graybench.identity import canonical, identity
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

    def recipe_evidence(*_args, condition_map, requirements, control_log):
        assert condition_map == frozen
        assert requirements is control_log is None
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


@pytest.mark.parametrize("recipe_schema", ("2", "3"))
@pytest.mark.parametrize(
    "changed",
    [
        None,
        "judge",
        "outcome",
        "clause",
        "source",
        "bind-finding",
        "missing-finding",
        "unknown-finding",
        "wrong-requirement",
        "duplicate-requirement",
    ],
)
def test_recipe_requirement_evidence_follows_frozen_controls(
    review_tool, tmp_path, monkeypatch, changed, recipe_schema
):
    task = "normal/qiskitHumanEval/66"
    source = "0" * 64
    public = "1" * 64
    manifest = {"track": "w-state-check", "public_contract_digest": public}
    judge = identity(manifest)
    oracle = {"test": "isolated test fixture"}
    clause = "Return a three-qubit circuit."
    finding = "Upstream accepted a circuit with the wrong width"
    finding_digest = sha256(finding.encode()).hexdigest()
    packet = {
        "schema_version": recipe_schema,
        "source_digest": source,
        "tasks": {
            task: {"judge_manifest": manifest, "judge_digest": judge, "trusted_payload": oracle}
        },
    }
    raw = canonical(packet)
    (tmp_path / "private-recipe-oracles.json").write_bytes(raw)
    report = {
        "recipe_oracles_schema_version": recipe_schema,
        "recipe_oracles_sha256": sha256(raw).hexdigest(),
        "source_digest": source,
    }
    coverage = {
        task: {
            "protected_public_digest": public,
            "protected_public": {"prompt": clause},
            "judge_digest": judge,
            "known_findings": [finding],
        }
    }
    requirements = {
        "schema_version": "1",
        "tasks": {
            task: [
                {
                    "requirement_id": "qubit-count",
                    "public_clause": clause,
                    "alternatives": ["correct"],
                    "mutants": ["incorrect"],
                }
            ],
        },
    }
    if changed in (
        "bind-finding",
        "missing-finding",
        "unknown-finding",
        "wrong-requirement",
        "duplicate-requirement",
    ):
        finding_key = "b" * 64 if changed == "unknown-finding" else finding_digest
        links = ["different-task"] if changed == "wrong-requirement" else ["qubit-count"]
        if changed == "duplicate-requirement":
            links.append(links[0])
        requirements["schema_version"] = "2"
        requirements["finding_requirements"] = {
            task: {} if changed == "missing-finding" else {finding_key: links}
        }
    controls = [
        {
            "case_key": f"{task}/{name}",
            "task_key": task,
            "case_digest": case,
            "expected": outcome,
            "actual": outcome,
            "judge_digest": judge,
            "judge_manifest_verified": True,
            "judge_predeclared": True,
            "judge_track": manifest["track"],
            "public_contract_digest": public,
        }
        for name, case, outcome in (("correct", "2" * 64, "pass"), ("incorrect", "3" * 64, "fail"))
    ]
    if changed == "judge":
        controls[0]["judge_digest"] = "9" * 64
    if changed == "outcome":
        controls[1]["actual"] = "pass"
    if changed == "clause":
        requirements["tasks"][task][0]["public_clause"] = "Return a five-qubit circuit."
    log = {
        "source_digest": "8" * 64 if changed == "source" else source,
        "file_sha256": "4" * 64,
        "controls": controls,
    }
    map_path = tmp_path / "requirements.json"
    map_path.write_bytes(canonical(requirements))
    log_path = tmp_path / "controls.jsonl"
    monkeypatch.setattr(review_tool, "inspect_oracle_review", lambda path, _cache: log)

    def bind(logs=log_path):
        return review_tool.bind_recipe_requirements(
            tmp_path, tmp_path, coverage, {task}, report, map_path, logs
        )

    if changed in {"missing-finding", "unknown-finding"}:
        with pytest.raises(ValueError, match="cover the frozen known findings"):
            bind()
        return
    if changed in {"wrong-requirement", "duplicate-requirement"}:
        with pytest.raises(ValueError, match="cite distinct verified requirements"):
            bind()
        return
    if changed in {"judge", "outcome", "clause", "source"}:
        with pytest.raises(ValueError, match="frozen|recorded|public prompt"):
            bind()
        return
    bound = bind()
    assert bound["control_log_sha256"] == log["file_sha256"]
    assert bound["requirements_sha256"] == sha256(map_path.read_bytes()).hexdigest()
    assert bound["tasks"][task] == [
        {
            "requirement_id": "qubit-count",
            "public_clause": clause,
            "oracle_case_digests": [identity(oracle)],
            "independent_alternative_digests": ["2" * 64],
            "wrong_mutant_digests": ["3" * 64],
        }
    ]
    if changed == "bind-finding":
        assert bound["finding_evidence"] == {
            task: {
                finding_digest: {
                    "finding": finding,
                    "requirement_ids": ["qubit-count"],
                }
            }
        }
    else:
        assert "finding_evidence" not in bound

    other_path = tmp_path / "other-controls.jsonl"
    logs = {
        log_path: {**log, "controls": controls[:1]},
        other_path: {**log, "file_sha256": "6" * 64, "controls": controls[1:]},
    }
    monkeypatch.setattr(review_tool, "inspect_oracle_review", lambda path, _cache: logs[path])
    split = bind((other_path, log_path))
    assert split["control_log_sha256s"] == ["4" * 64, "6" * 64]
    assert split["tasks"] == bound["tasks"]
    assert split == bind((log_path, other_path))

    with pytest.raises(ValueError, match="No matching recorded fail"):
        bind(log_path)
    logs[other_path]["source_digest"] = "7" * 64
    with pytest.raises(ValueError, match="frozen engine source"):
        bind((log_path, other_path))
    logs[other_path]["source_digest"] = source
    logs[other_path]["controls"].append({**controls[0], "actual": "fail"})
    with pytest.raises(ValueError, match="Conflicting records.*correct"):
        bind((log_path, other_path))
    logs[other_path] = log
    logs[log_path] = log
    assert bind((other_path, log_path)) == bound


def test_replay_bounds_the_supplied_file_size(review_tool, tmp_path, monkeypatch):
    import build_current_admission_review as builder

    manifest = b'{"reviews":[]}'

    def tiny_packet(
        _cache,
        _normal,
        _hard,
        output,
        *,
        include_recipe_oracles,
        condition_map,
        recipe_schema_version,
        control_logs,
    ):
        assert include_recipe_oracles
        assert condition_map is None
        assert recipe_schema_version == "1"
        assert control_logs == ()
        output.mkdir()
        (output / "manifest.json").write_bytes(manifest)
        (output / "coverage.json").write_bytes(b"{}")
        (output / "report.json").write_bytes(b"{}")
        return {}

    monkeypatch.setattr(builder, "build", tiny_packet)
    packet = tmp_path / "packet"
    packet.mkdir()
    (packet / "manifest.json").write_bytes(manifest)
    (packet / "coverage.json").write_bytes(b"{}")
    (packet / "report.json").write_bytes(b"{}")
    arguments = (tmp_path, tmp_path, tmp_path, packet)
    assert review_tool.replay_packet(*arguments, include_recipe_oracles=True)["files_verified"] == 3
    (packet / "coverage.json").write_bytes(b"{} ")
    with pytest.raises(ValueError, match="size limit"):
        review_tool.replay_packet(*arguments, include_recipe_oracles=True)
