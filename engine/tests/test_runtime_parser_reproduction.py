"""Verify that a reproduced QPY parser changes only its pinned Qiskit package."""

import json
import runpy
from pathlib import Path

import pytest

RUNTIME = Path(__file__).parents[1] / "runtime" / "verify_runtime.py"
BASE = "sha256:" + "1" * 64
PARSER = "sha256:" + "2" * 64
BASE_LAYER = "sha256:" + "3" * 64
PARSER_LAYER = "sha256:" + "4" * 64
BASE_PACKAGES = "qiskit==2.4.2\nnumpy==2.2.4\nscipy==1.18.1"
PARSER_PACKAGES = BASE_PACKAGES.replace("2.4.2", "2.5.2")
DEBIAN_PACKAGES = "graphviz\t2.42.4-3"


@pytest.mark.parametrize(
    ("changes", "missing"),
    [
        ({}, []),
        ({"layers": [PARSER_LAYER]}, ["base_layers"]),
        ({"layers": [BASE_LAYER]}, ["base_layers"]),
        ({"installed": PARSER_PACKAGES.replace("2.2.4", "2.3.0")}, ["python_packages_sha256"]),
        ({"debian": "graphviz\t2.43.0"}, ["debian_packages_sha256"]),
        ({"version": "2.4.2"}, ["qiskit_version"]),
    ],
)
def test_parser_must_extend_base_and_change_only_qiskit(tmp_path, monkeypatch, changes, missing):
    runtime = runpy.run_path(str(RUNTIME))
    observe = runtime["inspect"]
    fingerprint = runtime["_package_fingerprint"]
    default = json.loads(runtime["DEFAULT_FINGERPRINT"].read_text(encoding="utf-8"))
    python_count, python_sha = fingerprint(BASE_PACKAGES)
    debian_count, debian_sha = fingerprint(DEBIAN_PACKAGES)
    default.update(
        python_package_count=python_count,
        python_packages_sha256=python_sha,
        debian_package_count=debian_count,
        debian_packages_sha256=debian_sha,
    )
    expected = tmp_path / "fingerprint.json"
    expected.write_text(json.dumps(default), encoding="utf-8")

    def run(argv):
        if argv[1:3] == ["image", "inspect"]:
            image = argv[5]
            assert argv[3:5] == ["--platform", "linux/amd64"]
            return json.dumps(
                {
                    "Id": image,
                    "Os": "linux",
                    "Architecture": "amd64",
                    "RootFS": {
                        "Layers": [BASE_LAYER]
                        if image == BASE
                        else changes.get("layers", [BASE_LAYER, PARSER_LAYER])
                    },
                }
            )
        assert argv[1] == "run"
        assert argv[argv.index("--network") + 1] == "none"
        assert "--pull=never" in argv
        is_parser = PARSER in argv
        if argv[-1] == "freeze":
            return changes.get("installed", PARSER_PACKAGES) if is_parser else BASE_PACKAGES
        if argv[-1] == "-W":
            return changes.get("debian", DEBIAN_PACKAGES) if is_parser else DEBIAN_PACKAGES
        return json.dumps(
            {
                "python_version": "3.12.14",
                "qiskit_version": changes.get("version", "2.5.2") if is_parser else "2.4.2",
                "numpy_version": "2.2.4",
                "scipy_version": "1.18.1",
            }
        )

    monkeypatch.setitem(observe.__globals__, "_run", run)
    result = observe(BASE, "docker", expected, parser_image=PARSER)
    assert result["mismatched_fields"] == []
    assert result["parser"]["image_ref"] == PARSER
    assert result["parser"]["mismatched_fields"] == missing
    assert result["status"] == (
        "parser_fingerprint_mismatch" if missing else "matching_package_fingerprint"
    )


@pytest.mark.parametrize("parser", ["parser:latest", BASE])
def test_parser_requires_a_distinct_immutable_image(monkeypatch, parser):
    runtime = runpy.run_path(str(RUNTIME))
    observe = runtime["inspect"]

    def unexpected(command):
        pytest.fail(f"Docker ran before validating the image pair: {command}")

    monkeypatch.setitem(observe.__globals__, "_run", unexpected)
    with pytest.raises(ValueError, match="distinct immutable"):
        observe(BASE, "docker", runtime["DEFAULT_FINGERPRINT"], parser_image=parser)


@pytest.mark.parametrize("omit_version", [True, False])
def test_parser_does_not_mask_evaluator_fingerprint_failure(tmp_path, monkeypatch, omit_version):
    runtime = runpy.run_path(str(RUNTIME))
    observe = runtime["inspect"]
    expected = json.loads(runtime["DEFAULT_FINGERPRINT"].read_text(encoding="utf-8"))
    evaluator = {k: v for k, v in expected.items() if k != "schema_version"}
    if omit_version:
        del expected["qiskit_version"]
    else:
        evaluator["qiskit_version"] = "2.5.2"
    fingerprint = tmp_path / "fingerprint.json"
    fingerprint.write_text(json.dumps(expected), encoding="utf-8")

    def fake_observe(image, docker):
        assert image == BASE
        return evaluator, [], [BASE_LAYER]

    monkeypatch.setitem(observe.__globals__, "_observe", fake_observe)
    report = observe(BASE, "docker", fingerprint, parser_image=PARSER)
    assert report["status"] == "package_fingerprint_mismatch"
    assert report["mismatched_fields"] == ["qiskit_version"]


def test_docker_must_resolve_exact_image_id(monkeypatch):
    runtime = runpy.run_path(str(RUNTIME))
    inspect_runtime = runtime["inspect"]

    def run(command):
        assert command[1:3] == ["image", "inspect"]
        return json.dumps({"Id": PARSER, "Os": "linux", "Architecture": "amd64"})

    monkeypatch.setitem(inspect_runtime.__globals__, "_run", run)
    with pytest.raises(ValueError, match="did not resolve the declared image ID"):
        inspect_runtime(BASE, "docker", runtime["DEFAULT_FINGERPRINT"])
