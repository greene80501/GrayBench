import json

import pytest
from test_holdout import screen as screen
from test_holdout_admission import qualified_controls as qualified_controls
from test_holdout_admission import signed_controls as signed_controls
from test_holdout_preflight import preflight as preflight

from graybench.identity import canonical


@pytest.fixture
def pair(signed_controls, tmp_path, monkeypatch):
    invoke, inputs, _, target_digest, signers, reviews = signed_controls
    proof = (*inputs, signers)
    approved = (*reviews[0], *reviews[1])
    monkeypatch.setattr(
        "graybench.campaign_runner.Transport",
        lambda *_args, **_kwargs: pytest.fail("comparison reached a provider"),
    )
    ledgers = []
    for side in ("left", "right"):
        model, setup, ledger = (tmp_path / f"{side}.{ext}" for ext in ("json", "setup", "sqlite"))
        model.write_bytes(
            canonical(
                {
                    "adapter": "ollama",
                    "model": side,
                    "base_url": "http://127.0.0.1:32567",
                }
            )
        )
        invoke("holdout-campaign-plan", *proof, model, setup, "--name", side, *approved)
        created = invoke("holdout-campaign-create", *proof, setup, ledger, *approved)
        ledgers.append((ledger, created["run_id"]))
    return invoke, proof, approved, ledgers, target_digest


def test_holdout_comparison_freezes_order_and_replays_unscored_report(pair, tmp_path, capsys):
    invoke, proof, approved, (left, right), _ = pair
    plan, report = tmp_path / "pair-plan.json", tmp_path / "pair-report.json"
    options = ("--seed", "17", "--configuration-comparison", "Matched fixture sampling.")
    frozen = invoke("holdout-comparison-plan", *proof, *left, *right, plan, *options, *approved)
    assert frozen["provider_requests"] == 0
    saved = json.loads(plan.read_bytes())
    assert [row["run_id"] for row in saved["holdout_runs"]] == [left[1], right[1]]
    assert saved["left"]["holdout_admission_digest"] == saved["right"]["holdout_admission_digest"]
    assert "PRIVATE_TEST_MARKER" not in plan.read_text()
    result = invoke("holdout-compare", *proof, *left, *right, plan, report, *approved)
    assert result["status"] == "unscored"
    assert result["holdout_by_suite"] == {"normal": None, "hard": None}
    assert invoke("holdout-compare-verify", *proof, *left, *right, plan, report, *approved)[
        "verified"
    ]
    with pytest.raises(SystemExit):
        invoke("holdout-compare-verify", *proof, *right, *left, plan, report, *approved)
    assert "frozen holdout run identity" in capsys.readouterr().err
    report.write_bytes(report.read_bytes() + b"\n")
    with pytest.raises(SystemExit):
        invoke("holdout-compare-verify", *proof, *left, *right, plan, report, *approved)
    assert "saved holdout comparison differs" in capsys.readouterr().err.lower()


def test_holdout_comparison_rejects_same_run(pair, tmp_path, capsys):
    invoke, proof, approved, (left, _), _ = pair
    with pytest.raises(SystemExit):
        invoke(
            "holdout-comparison-plan",
            *proof,
            *left,
            *left,
            tmp_path / "same.json",
            "--seed",
            "3",
            "--configuration-comparison",
            "Fixture",
            *approved,
        )
    assert "distinct runs" in capsys.readouterr().err
