import json
from hashlib import sha256

import pytest

from graybench.cli import main
from graybench.identity import canonical


def task(suite, name, family, prose, body):
    header = f"def {name}(value):\n"
    return {
        "public": {
            "suite": suite,
            "task_id": f"test/{name}",
            "family_id": family,
            "prompt": header + f'    """{prose}"""\n' if suite == "normal" else prose,
            "entry_point": name,
            "prompt_format": "function_completion" if suite == "normal" else "standalone_function",
        },
        "canonical_solution": body if suite == "normal" else header + body,
        "upstream_test": "def check(candidate):\n    raise Exception('PRIVATE_TEST_MARKER')\n",
        "upstream_difficulty": "authored",
    }


def family(name, prose, body):
    return {
        "author": "independent-author-example",
        "authored_on": "2026-11-22",
        "license": "Apache-2.0",
        "authorship_evidence_sha256": "a" * 64,
        "tasks": [task(suite, name, f"held/{name}", prose, body) for suite in ("normal", "hard")],
    }


@pytest.fixture
def screen(tmp_path, monkeypatch):
    from graybench.datasets import JudgeTask

    pinned = {
        suite: tuple(
            JudgeTask.model_validate(item)
            for item in family(
                "development",
                "Sort the given state entries and count the surviving nonzero entries.",
                "    ordered = sorted(value)\n    return sum(node != 0 for node in ordered)\n",
            )["tasks"]
            if item["public"]["suite"] == suite
        )
        for suite in ("normal", "hard")
    }
    monkeypatch.setattr("graybench.holdout.load_suite", lambda suite, cache: pinned[suite])
    split, report = (tmp_path / name for name in ("private-split.json", "private-report.json"))

    def invoke(*options):
        monkeypatch.setattr(
            "sys.argv",
            [
                "graybench",
                "holdout-screen",
                str(split),
                str(tmp_path),
                str(report),
                *map(str, options),
            ],
        )
        main()

    return split, report, invoke


def populate(path, *families):
    path.write_bytes(
        canonical({"schema_version": "1", "version": "private-demo-v1", "families": families})
    )


def test_replays_private_screen_and_binds_private_test_bytes(screen, capsys):
    split, report, invoke = screen
    first = family("distinct", "Return four phase labels.", '    return ["j", "-j"] * 2\n')
    populate(split, first)
    invoke()
    raw = report.read_bytes()
    result = json.loads(raw)
    assert result["holdout_sha256"] == sha256(split.read_bytes()).hexdigest()
    assert result["flagged_pairs"] == []
    assert not result["publication_eligible"]
    assert "PRIVATE_TEST_MARKER" not in raw.decode()
    capsys.readouterr()
    invoke("--check")
    assert report.read_bytes() == raw
    assert json.loads(capsys.readouterr().out)["verified"]

    first["tasks"][0]["upstream_test"] += "# audited revision\n"
    populate(split, first)
    with pytest.raises(SystemExit):
        invoke("--check")
    assert report.read_bytes() == raw


def test_flags_renamed_python_and_private_development_overlap(screen, tmp_path):
    split, report, invoke = screen
    renamed = family(
        "renamed",
        "Count active signals after ordering them.",
        "    prepared = sorted(value)\n    return sum(signal != 1 for signal in prepared)\n",
    )
    other = family("other", "Return the sum of a tuple of labels.", "    return tuple(value)\n")
    development = tmp_path / "development.json"
    variant = task(
        "hard",
        "used_before",
        "seen",
        other["tasks"][1]["public"]["prompt"],
        "    return list(value)\n",
    )
    development.write_bytes(canonical([variant["public"]]))
    populate(split, renamed, other)
    invoke("--development", development)
    result = json.loads(report.read_bytes())
    rows = result["flagged_pairs"]
    assert result["development_corpora"]["development/1"]["python_reference_records"] == 0
    assert any("same_python_structure" in row["reasons"] for row in rows)
    assert any(
        "same_prompt" in row["reasons"] and row["comparison_corpus"] == "development/1"
        for row in rows
    )
    assert all(row["holdout_task"] != row["comparison_task"] for row in rows)
    assert all(
        not any("python" in reason for reason in row["reasons"])
        for row in rows
        if row["comparison_corpus"] == "development/1"
    )


def test_flags_similar_prompts_across_distinct_holdout_families(screen):
    split, report, invoke = screen
    prose = (
        "Prepare a block diagonal array of phases in the original order and return the selected "
        "labels while retaining their numeric signs for every supplied row in the array."
    )
    first = family("first", prose, "    return complex(value)\n")
    second = family("second", prose.replace("selected", "requested"), "    return int(value) + 1\n")
    populate(split, first, second)
    invoke()
    pairs = json.loads(report.read_bytes())["flagged_pairs"]
    assert pairs
    assert all(row["comparison_corpus"] == "holdout" for row in pairs)
    assert any("similar_prompt" in row["reasons"] for row in pairs)


def test_rejects_mismatched_pairs_and_redacts_private_input(screen, capsys):
    split, report, invoke = screen
    proposed = family("incomplete", "Return a circuit.", "    return None\n")
    proposed["tasks"][1]["public"]["family_id"] = "PRIVATE_MISMATCH_MARKER"
    populate(split, proposed)
    with pytest.raises(SystemExit):
        invoke()
    assert not report.exists()
    assert "PRIVATE_MISMATCH_MARKER" not in capsys.readouterr().err
