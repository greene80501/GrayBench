import hashlib
import json
import sys

import pytest

from graybench.baseline_audit import audit_baseline, load_baseline
from graybench.campaign_setup import CampaignSetup
from graybench.cli import main
from graybench.datasets import JudgeTask
from graybench.evaluation_campaign import cohort_identities
from graybench.identity import canonical
from graybench.provenance import source_manifest
from graybench.upstream import UpstreamJudge


def baseline_record():
    return {
        "schema_version": "1",
        "id": "paper-table-ii",
        "source_url": "https://example.org/publication",
        "source_location": "Table II",
        "source_accessed": "2026-11-28",
        "model_label": "test-model",
        "score_percent": 46.53,
        "metric_label": "pass@1",
        "conditions": {"task_count": 101, "repeats_per_task": 1},
    }


def public_dataset(task, test):
    rows = [
        {
            "task_id": f"qiskitHumanEval/{number}",
            "prompt": task.prompt + "\n",
            "entry_point": task.entry_point,
            "test": test,
            "canonical_solution": "return x + 1",
            "difficulty_scale": "basic",
        }
        for number in range(151)
    ]
    return b"\n".join(map(canonical, rows)) + b"\n"


def test_condition_states_do_not_imply_score_comparability(protocol, task):
    report = audit_baseline(load_baseline(canonical(baseline_record())), protocol, (task,))
    conditions = report["condition_checks"]
    assert conditions["task_count"] == {"published": 101, "planned": 1, "status": "differs"}
    assert (
        conditions["model_label"]["status"] == conditions["repeats_per_task"]["status"] == "matches"
    )
    assert conditions["client_system_prompt_present"] == {
        "published": None,
        "planned": False,
        "status": "unknown",
    }
    assert conditions["model_checkpoint"]["status"] == "unknown"
    assert conditions["effective_decoding"]["status"] == "unknown"
    assert report["classification"] == "contextual_reference"
    assert report["score_comparison_status"] == "no_observed_run"


def test_rejects_ambiguous_record_and_inconsistent_roster():
    record = baseline_record()
    raw = canonical(record).replace(b'"task_count":101', b'"task_count":101,"task_count":1')
    with pytest.raises(ValueError, match="Duplicate"):
        load_baseline(raw)
    record["conditions"]["task_keys"] = ["hard/qiskitHumanEval/0"]
    with pytest.raises(ValueError, match="task count"):
        load_baseline(canonical(record))


def test_empty_but_explicit_system_prompt_is_a_configured_message(protocol, task):
    record = baseline_record()
    record["conditions"]["client_system_prompt_present"] = True
    report = audit_baseline(
        load_baseline(canonical(record)),
        protocol.model_copy(update={"system_prompt": ""}),
        (task,),
    )
    assert report["condition_checks"]["client_system_prompt_present"]["status"] == "matches"
    assert report["graybench_plan"]["client_system_prompt_digest"] is not None


def test_reference_artifact_checks_revised_prompt_and_pinned_test(protocol, task):
    record = baseline_record()
    private = JudgeTask(
        public=task,
        canonical_solution="return x + 1",
        upstream_difficulty="basic",
        upstream_test="def check(candidate): pass",
    )
    corpus = public_dataset(task, private.upstream_test)
    record["reference_corpus"] = {
        "url": "https://example.org/public-tasks.jsonl",
        "sha256": hashlib.sha256(corpus).hexdigest(),
    }
    baseline = load_baseline(canonical(record))
    with pytest.raises(ValueError, match="SHA-256"):
        audit_baseline(baseline, protocol, (task,), (private,), corpus + b"\n")
    omitted = audit_baseline(baseline, protocol, (task,))["reference_corpus"]
    assert omitted == {
        **record["reference_corpus"],
        "comparison_status": "not_supplied",
        "relationship_to_published_score": "unverified",
    }
    with pytest.raises(ValueError, match="unexpected"):
        audit_baseline(
            load_baseline(canonical(baseline_record())), protocol, (task,), (private,), corpus
        )
    with pytest.raises(ValueError, match="exactly"):
        audit_baseline(baseline, protocol, (task,), (), corpus)
    revised = task.model_copy(update={"prompt": task.prompt + "\n", "entry_point": "revised"})
    report = audit_baseline(baseline, protocol, (revised,), (private,), corpus)
    assert all(
        check["status"] == "unknown"
        for name, check in report["condition_checks"].items()
        if name in {"dataset_revision", "task_keys"}
    )
    reference = report["reference_corpus"]
    assert reference["comparison_status"] == "compared"
    assert reference["relationship_to_published_score"] == "unverified"
    hard = reference["by_suite"]["hard"]
    assert hard["overlap_count"] == 1
    assert hard["reference_only_count"] == 150
    assert hard["planned_only_task_ids"] == []
    assert hard["different_field_task_ids"] == {
        "planned_public_prompt": [],
        "planned_entry_point": ["qiskitHumanEval/0"],
        "pinned_upstream_test": [],
    }
    assert task.prompt not in json.dumps(report)


def test_reference_accepts_a_partial_roster_and_rejects_duplicates(protocol, task):
    fields = {"task_id": "qiskitHumanEval/7", "prompt": "p", "entry_point": "answer", "test": "t"}
    private = JudgeTask(
        public=task, canonical_solution="private", upstream_test="test", upstream_difficulty="basic"
    )
    record = baseline_record()
    corpus = canonical(fields) + b"\n"
    record["reference_corpus"] = {
        "url": "https://example.org/partial.jsonl",
        "sha256": hashlib.sha256(corpus).hexdigest(),
    }
    result = audit_baseline(load_baseline(canonical(record)), protocol, (task,), (private,), corpus)
    hard = result["reference_corpus"]["by_suite"]["hard"]
    assert hard["planned_only_task_ids"] == ["qiskitHumanEval/0"]
    assert hard["reference_only_count"] == 1 and hard["overlap_count"] == 0

    doubled = corpus + corpus
    record["reference_corpus"]["sha256"] = hashlib.sha256(doubled).hexdigest()
    with pytest.raises(ValueError, match="Duplicate reference task"):
        audit_baseline(load_baseline(canonical(record)), protocol, (task,), (private,), doubled)


def test_cli_validates_frozen_request_and_refuses_to_overwrite(
    tmp_path, monkeypatch, capsys, protocol, task
):
    image = "sha256:" + "0" * 64
    private = JudgeTask(
        public=task, canonical_solution="private", upstream_test="test", upstream_difficulty="basic"
    )
    bindings = cohort_identities((private,), UpstreamJudge(image=image))
    protocol = protocol.model_copy(
        update={
            "track": "upstream",
            "generation_code_digest": source_manifest()["digest"],
            **{key: bindings[key] for key in ("dataset_digest", "runtime_digest", "judge_digest")},
        }
    )
    setup_path = tmp_path / "setup.json"
    setup_path.write_text(CampaignSetup(protocol=protocol, image=image).model_dump_json())
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_bytes(canonical(baseline_record()))
    output = tmp_path / "audit.json"
    monkeypatch.setattr(
        "graybench.campaign_setup.load_suite",
        lambda suite, _: (private,) if suite == "hard" else (),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["graybench", "baseline-audit", *map(str, (baseline_path, setup_path, tmp_path, output))],
    )
    main()
    result = json.loads(capsys.readouterr().out)
    saved = output.read_bytes()
    assert result["report_sha256"] == hashlib.sha256(saved).hexdigest()
    assert (
        json.loads(saved)["graybench_plan"]["setup_sha256"]
        == hashlib.sha256(setup_path.read_bytes()).hexdigest()
    )
    with pytest.raises(FileExistsError):
        main()
    assert output.read_bytes() == saved

    setup_bytes = setup_path.read_bytes()
    setup_path.write_bytes(setup_bytes.replace(b'"image":', b'"image":null,"image":'))
    with pytest.raises(ValueError, match="Duplicate"):
        main()

    setup = json.loads(setup_bytes)
    setup["protocol"]["generation_code_digest"] = "f" * 64
    setup_path.write_bytes(canonical(setup))
    with pytest.raises(ValueError, match="generation source"):
        main()

    setup = json.loads(setup_bytes)
    setup["protocol"]["request_digests"][protocol.task_keys[0]] = "a" * 64
    setup_path.write_bytes(canonical(setup))
    with pytest.raises(ValueError, match="Frozen request"):
        main()
