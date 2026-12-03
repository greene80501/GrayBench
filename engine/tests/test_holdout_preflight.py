import json

import pytest
from test_holdout import family, populate
from test_holdout import screen as screen

from graybench.cli import main
from graybench.identity import canonical

IMAGE = "sha256:" + "8" * 64


@pytest.fixture
def preflight(screen, tmp_path, capsys, monkeypatch):
    split, report, screen_call = screen
    target, controls, plan = (tmp_path / f"{name}.json" for name in ("target", "controls", "plan"))
    item = family("private_sample", "Double the input value.", "    return value * 2\n")
    populate(split, item)
    screen_call()

    def invoke(*args):
        capsys.readouterr()
        monkeypatch.setattr("sys.argv", ["graybench", *map(str, args)])
        main()
        return json.loads(capsys.readouterr().out)

    invoke("holdout-review-target", split, tmp_path, report, target)
    rows = [
        {
            "task_key": f"{suite}/test/private_sample",
            "name": name,
            "expected": expected,
            "completion": "def private_sample(value):\n    " + expression + "\n",
            "rationale": rationale,
        }
        for suite in ("normal", "hard")
        for name, expected, expression, rationale in (
            ("add", "pass", "return value + value", "Correct by addition."),
            ("fixed", "fail", "return 1", "Ignores the input."),
        )
    ]

    def freeze(data):
        controls.write_bytes(canonical(data))
        return invoke(
            "holdout-preflight-plan",
            split,
            tmp_path,
            report,
            target,
            controls,
            plan,
            "--image",
            IMAGE,
        )

    return freeze, rows, plan, split, controls


def test_holdout_preflight_freezes_both_suites_without_private_code(preflight):
    freeze, rows, plan, _, _ = preflight
    result = freeze(rows)
    raw = plan.read_bytes()
    record = json.loads(raw)
    assert result["planned_controls"] == 6
    assert result["tasks"] == 2
    assert {item["task_key"] for item in record["cases"]} == {
        "normal/test/private_sample",
        "hard/test/private_sample",
    }
    assert sum(item["expected"] == "pass" for item in record["cases"]) == 4
    assert record["image"] == IMAGE
    assert record["extraction"] == "unique_entrypoint_fence_v6"
    assert b"PRIVATE_TEST_MARKER" not in raw
    assert b"return value" not in raw
    assert b"Correct by addition" not in raw


def test_holdout_preflight_requires_a_wrong_control_for_each_task(preflight, capsys):
    freeze, rows, plan, _, _ = preflight
    with pytest.raises(SystemExit):
        freeze(rows[:-1])
    assert "pass and fail" in capsys.readouterr().err
    assert not plan.exists()


def test_holdout_preflight_rejects_the_same_assembled_program_twice(preflight, capsys):
    freeze, rows, plan, _, _ = preflight
    rows[-2]["completion"] = "def private_sample(value):\n    return value * 2  # repeat\n"
    with pytest.raises(SystemExit):
        freeze(rows)
    assert "distinct executable programs" in capsys.readouterr().err
    assert not plan.exists()
