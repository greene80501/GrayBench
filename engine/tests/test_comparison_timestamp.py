"""Exercise independent time receipts without exposing prompts or contacting a TSA."""

import json
import os
import runpy
import subprocess
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from graybench.fs_paths import executable_on_absolute_path
from graybench.identity import canonical
from graybench.ledger import Ledger
from test_binary_comparison import binary_fixture
from test_comparison import setup
from test_protocol_identity import archived_run

from graybench.providers import Ollama

SCRIPT = Path(__file__).parents[2] / "docs/reliability-evidence/verify_comparison_timestamp.py"


@pytest.fixture(scope="module")
def authority(tmp_path_factory):
    executable = os.environ.get("GRAYBENCH_TEST_OPENSSL") or executable_on_absolute_path("openssl")
    if not executable:
        pytest.skip("Requires an OpenSSL executable for the local timestamp authority")
    directory = tmp_path_factory.mktemp("authority")

    def run(*args):
        subprocess.run(
            [executable, *args], cwd=directory, check=True, capture_output=True, timeout=30
        )

    run(
        "req",
        "-new",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-noenc",
        "-subj",
        "/CN=Fixture Root",
        "-days",
        "2",
        "-keyout",
        "root.key",
        "-out",
        "root.pem",
        "-addext",
        "basicConstraints=critical,CA:TRUE",
        "-addext",
        "keyUsage=critical,keyCertSign,cRLSign",
    )
    run(
        "req",
        "-new",
        "-newkey",
        "rsa:2048",
        "-noenc",
        "-subj",
        "/CN=Fixture TSA",
        "-keyout",
        "tsa.key",
        "-out",
        "tsa.csr",
    )
    (directory / "extensions.cnf").write_text(
        "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
        "extendedKeyUsage=critical,timeStamping\n",
        encoding="ascii",
    )
    run(
        "x509",
        "-req",
        "-in",
        "tsa.csr",
        "-CA",
        "root.pem",
        "-CAkey",
        "root.key",
        "-CAcreateserial",
        "-out",
        "tsa.pem",
        "-days",
        "2",
        "-extfile",
        "extensions.cnf",
    )
    config = (
        "[tsa]\ndefault_tsa = local\n[local]\n"
        "serial = serial.txt\nsigner_cert = tsa.pem\nsigner_key = tsa.key\n"
        "signer_digest = sha256\ncerts = root.pem\ndefault_policy = 1.2.3.4.5\n"
        "digests = sha256\naccuracy = secs:1,millisecs:23,microsecs:456\n"
        "ordering = no\ntsa_name = yes\ness_cert_id_chain = no\ness_cert_id_alg = sha256\n"
    )
    (directory / "tsa.cnf").write_text(config, encoding="ascii")
    return directory, run, executable


@pytest.mark.parametrize("planner", [setup, binary_fixture])
def test_timestamp_binds_plan_and_exact_runs(
    authority, protocol, task, tmp_path, monkeypatch, planner
):
    module = runpy.run_path(str(SCRIPT))
    directory, run, executable = authority
    plan, tasks = planner(protocol, task)
    frozen = canonical(plan.model_dump(mode="json"))
    left_path, right_path = (tmp_path / f"{side}.sqlite" for side in ("left", "right"))
    with closing(Ledger(left_path)) as left, closing(Ledger(right_path)) as right:
        a, b = left.create_run(plan.left), right.create_run(plan.right)
        pair = (left_path, a, right_path, b)
        committed = canonical(module["freeze_preregistration"](frozen, *pair))
        (directory / "commitment.json").write_bytes(committed)
        run("ts", "-query", "-data", "commitment.json", "-sha256", "-cert", "-out", "plan.tsq")
        run("ts", "-reply", "-config", "tsa.cnf", "-queryfile", "plan.tsq", "-out", "plan.tsr")
        receipt = (directory / "plan.tsr").read_bytes()
        trusted = (directory / "root.pem").read_bytes()
        inputs = (frozen, committed, receipt, trusted, executable)
        verify = module["verify_preregistration"]
        empty = verify(*inputs, *pair)
        stamp = empty["timestamp"]
        assert stamp["accuracy_microseconds"] == 1023456
        assert empty["ordering"] == "no_recorded_attempts"
        altered = json.loads(committed)
        altered["runs"][0]["creation_event_digest"] = "0" * 64
        with pytest.raises(ValueError, match="commitment differs"):
            verify(frozen, canonical(altered), receipt, trusted, executable, *pair)
        time = datetime.fromisoformat(stamp["signed_utc_time"])

        alternate = left.create_run(plan.left)
        with pytest.raises(ValueError, match="commitment differs"):
            verify(*inputs, left_path, alternate, right_path, b)
        with pytest.raises(ValueError, match="Recorded run differs"):
            verify(*inputs, right_path, b, left_path, a)

        monkeypatch.setattr(
            "graybench.ledger.now", lambda: (time + timedelta(seconds=2)).isoformat()
        )
        sample = left.samples(a)[0]
        left.begin_attempt(sample["id"], Ollama().prepare(plan.left.model, tasks[0].public, None))
        checked = verify(*inputs, *pair)
        assert checked["ordering"] == "timestamp_bound_before_recorded_attempts"
        assert checked["runs"][0]["attempts"] == 1 and checked["runs"][1]["attempts"] == 0
        with pytest.raises(ValueError, match="before recording any attempts"):
            module["freeze_preregistration"](frozen, *pair)

        monkeypatch.setattr(
            "graybench.ledger.now", lambda: (time + timedelta(seconds=1)).isoformat()
        )
        sample = right.samples(b)[0]
        right.begin_attempt(sample["id"], Ollama().prepare(plan.right.model, tasks[0].public, None))
        overlap = verify(*inputs, *pair)
        assert overlap["ordering"] == "timestamp_accuracy_overlaps_recorded_attempt"

        changed_plan = canonical(
            plan.model_copy(update={"configuration_comparison": "changed"}).model_dump(mode="json")
        )
        with pytest.raises(ValueError, match="commitment differs"):
            verify(changed_plan, committed, receipt, trusted, executable, *pair)
        with pytest.raises(ValueError, match="certificate or imprint"):
            module["verify_timestamp"](committed + b" ", receipt, trusted, executable)
        with pytest.raises(ValueError, match="certificate or imprint"):
            module["verify_timestamp"](
                committed, receipt, (directory / "tsa.pem").read_bytes(), executable
            )


def test_verify_rejects_serialization_drift(tmp_path, protocol):
    module = runpy.run_path(str(SCRIPT))
    path = tmp_path / "archived.sqlite"
    with closing(Ledger(path)) as ledger:
        run, _ = archived_run(ledger, protocol)
        assert ledger.verify()["integrity"] == "verified"
    with pytest.raises(ValueError, match="Recorded run differs"):
        module["ledger_snapshot"](path, run, protocol)


def test_optional_accuracy_and_explicit_zero_subseconds_are_distinct():
    module = runpy.run_path(str(SCRIPT))
    prefix = "Policy OID: 1.2.3\nHash Algorithm: sha256\nTime stamp: Nov 29 03:33:59 2026 GMT\n"
    describe = module["describe_timestamp"]
    assert describe(prefix + "Accuracy: unspecified")[1] is None
    with pytest.raises(ValueError, match="Invalid timestamp accuracy"):
        describe(prefix + "Accuracy: unspecified seconds, 0x00 millis, unspecified micros")


def test_timestamp_commitment_requires_distinct_runs(tmp_path, protocol, task):
    from graybench.comparison import make_plan

    module = runpy.run_path(str(SCRIPT))
    original, tasks = setup(protocol, task)
    same_protocol = make_plan(
        original.left, original.left, tasks, seed=5, configuration_comparison="repeat fixture"
    )
    path = tmp_path / "one.sqlite"
    with closing(Ledger(path)) as book:
        run = book.create_run(same_protocol.left)
        with pytest.raises(ValueError, match="distinct run identities"):
            module["freeze_preregistration"](
                canonical(same_protocol.model_dump(mode="json")), path, run, path, run
            )
