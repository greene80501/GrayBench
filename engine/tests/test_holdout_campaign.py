import json
from contextlib import closing

import pytest
from test_holdout import screen as screen
from test_holdout_admission import qualified_controls as qualified_controls
from test_holdout_admission import signed_controls as signed_controls
from test_holdout_preflight import preflight as preflight

from graybench.identity import canonical, identity
from graybench.ledger import Ledger, StateError
from graybench.providers import adapter


def test_holdout_campaign_binds_admission_and_stops_before_transport(
    signed_controls, tmp_path, monkeypatch, capsys
):
    invoke, inputs, _, target_digest, signers, reviews = signed_controls
    model, setup, db = (tmp_path / name for name in ("model.json", "setup.json", "campaign.sqlite"))
    model.write_bytes(
        canonical(
            {
                "adapter": "ollama",
                "model": "holdout-fixture",
                "base_url": "http://127.0.0.1:32567",
            }
        )
    )
    approved = (*reviews[0], *reviews[1])
    proof = (*inputs, signers)
    with pytest.raises(SystemExit):
        invoke("holdout-campaign-plan", *proof, model, setup, "--name", "fixture", *reviews[0])
    assert "two approved independent reviews" in capsys.readouterr().err
    assert not setup.exists()

    plan = invoke("holdout-campaign-plan", *proof, model, setup, "--name", "fixture", *approved)
    raw = setup.read_bytes()
    frozen = json.loads(raw)
    assert plan["planned_samples"] == 2
    assert plan["provider_requests"] == 0
    assert frozen["protocol"]["track"] == "graybench-private-holdout-v1"
    assert frozen["holdout_admission"]["target_digest"] == target_digest
    assert identity(frozen["holdout_admission"]) == frozen["protocol"]["holdout_admission_digest"]
    assert set(frozen["protocol"]["task_keys"]) == {
        "normal/test/private_sample",
        "hard/test/private_sample",
    }
    assert b"PRIVATE_TEST_MARKER" not in raw
    assert b"return value" not in raw

    created = invoke("holdout-campaign-create", *proof, setup, db, *approved)
    assert created["provider_requests"] == 0
    run_id = created["run_id"]
    assert invoke("campaign-run", db, run_id, tmp_path)["reason"] == "holdout_admission_required"
    monkeypatch.setattr(
        "graybench.campaign_runner.Transport",
        lambda *_args, **_kwargs: pytest.fail("unverified holdout reached transport"),
    )
    checked = invoke("holdout-campaign-verify", *proof, db, run_id, *approved)
    assert checked["summary"]["holdout_target_digest"] == target_digest
    assert checked["summary"]["pass_at_1"] is None
    with closing(Ledger(db)) as ledger:
        protocol = ledger.protocol(run_id)
        sample = ledger.samples(run_id)[0]
        from graybench.contracts import PublicTask

        split = json.loads(inputs[0].read_bytes())
        public = next(
            PublicTask.model_validate(task["public"])
            for task in split["families"][0]["tasks"]
            if sample["task_key"].startswith(task["public"]["suite"])
        )
        request = adapter(protocol.model.adapter).prepare(protocol.model, public, None)
        with pytest.raises(StateError, match="frozen private holdout admission"):
            ledger.begin_attempt(sample["id"], request)
    signers.write_bytes(signers.read_bytes() + b"# new policy bytes\n")
    with pytest.raises(SystemExit):
        invoke("holdout-campaign-run", *proof, db, run_id, *approved)
    assert "admission differs from the frozen campaign" in capsys.readouterr().err
    with closing(Ledger(db)) as ledger:
        assert ledger.db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == 0
