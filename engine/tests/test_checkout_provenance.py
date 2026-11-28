"""Record the observed Git tree without treating HEAD alone as source evidence."""

import hashlib
import json
import shutil
import subprocess

import pytest

from graybench.identity import canonical, identity
from graybench.ledger_bundle import export_ledger_bundle, verify_ledger_bundle
from graybench.provenance import environment, source_manifest


def manifest_for(package):
    files = {
        path.relative_to(package).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in package.rglob("*.py")
    }
    return {"digest": identity(files), "files": files}


@pytest.fixture
def checkout(tmp_path, request):
    git = shutil.which("git")
    if git is None:
        pytest.skip("Git executable required for a checkout fixture")
    version = subprocess.run(
        [git, "--no-lazy-fetch", "--version"], capture_output=True, check=False, timeout=10
    )
    if version.returncode != 0:
        pytest.skip("Git executable does not support read-only partial-clone observation")
    top = tmp_path / "fixture repo"
    engine = top / "engine"
    package = engine / "src" / "graybench"
    package.mkdir(parents=True)
    (package / "engine.py").write_bytes(b"answer = 1\n")
    (package / "MODULE.PY").write_bytes(b"known = 2\n")
    (engine / "pyproject.toml").write_bytes(b"[project]\nname = 'fixture'\n")
    (engine / "uv.lock").write_bytes(b"version = 1\n")

    def run(*args):
        return subprocess.run(
            [git, "-C", str(top), *args],
            capture_output=True,
            check=True,
            timeout=10,
        ).stdout.strip()

    run("init", "-q", f"--object-format={getattr(request, 'param', 'sha1')}")
    run("-c", "core.autocrlf=false", "add", "engine")
    run(
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "-qm",
        "Known engine",
        "--no-gpg-sign",
    )
    return top, package, run("rev-parse", "HEAD").decode("ascii")


@pytest.mark.parametrize("checkout", ["sha1", "sha256"], indirect=True)
def test_checkout_observes_exact_bytes_and_ignores_unrelated_files(checkout, monkeypatch):
    from graybench.checkout_provenance import capture_checkout

    top, package, commit = checkout
    (top / "untracked-research.txt").write_text("irrelevant", encoding="utf-8")
    monkeypatch.setenv("GIT_DIR", str(top / "unrelated.git"))
    source = manifest_for(package)
    result = capture_checkout(source, package=package)
    assert result["source_digest"] == source["digest"]
    assert result["commit"] == commit
    assert result["source_matches_commit"] is True
    assert result["dependencies_match_commit"] is True
    locked = package.parents[1] / "uv.lock"
    assert result["dependency_sha256"]["uv.lock"] == hashlib.sha256(locked.read_bytes()).hexdigest()
    assert str(top) not in json.dumps(result)


@pytest.mark.parametrize("change", ["changed_source", "new_source", "removed_source", "lockfile"])
def test_checkout_distinguishes_committed_sources_from_working_changes(checkout, change):
    from graybench.checkout_provenance import capture_checkout

    _, package, commit = checkout
    engine = package.parents[1]
    if change == "changed_source":
        (package / "engine.py").write_bytes(b"answer = 2\n")
    elif change == "new_source":
        (package / "added.py").write_bytes(b"another = 3\n")
    elif change == "removed_source":
        (package / "engine.py").unlink()
    else:
        (engine / "uv.lock").write_bytes(b"version = 2\n")
    result = capture_checkout(manifest_for(package), package=package)
    assert result["commit"] == commit
    assert result["source_matches_commit"] is (change == "lockfile")
    assert result["dependencies_match_commit"] is (change != "lockfile")


def test_installed_source_can_record_provenance_without_a_repository(tmp_path):
    from graybench.checkout_provenance import capture_checkout

    package = tmp_path / "site-packages" / "graybench"
    package.mkdir(parents=True)
    (package / "engine.py").write_bytes(b"answer = 1\n")
    source = manifest_for(package)
    checkout = capture_checkout(source, package=package)
    assert checkout["source_digest"] == source["digest"]
    assert checkout["commit"] is None
    assert checkout["source_matches_commit"] is None
    assert checkout["dependencies_match_commit"] is None
    assert checkout["dependency_sha256"] == {}


def test_working_dependency_hashes_are_available_even_without_git(checkout, monkeypatch):
    from graybench.checkout_provenance import capture_checkout

    _, package, _ = checkout
    monkeypatch.setattr("graybench.checkout_provenance.executable_on_absolute_path", lambda _: None)
    observed = capture_checkout(manifest_for(package), package=package)
    assert observed["commit"] is None and observed["source_matches_commit"] is None
    assert observed["dependencies_match_commit"] is None
    assert set(observed["dependency_sha256"]) == {"pyproject.toml", "uv.lock"}


def test_enclosing_repository_without_tracked_engine_is_unavailable(checkout):
    from graybench.checkout_provenance import capture_checkout

    top, tracked_package, _ = checkout
    copied = top / "copied" / "engine"
    shutil.copytree(tracked_package.parents[1], copied)
    package = copied / "src" / "graybench"
    observation = capture_checkout(manifest_for(package), package=package)
    assert observation["commit"] is None
    assert observation["source_matches_commit"] is None


def test_bad_checkout_context_cannot_create_an_unreportable_run(ledger, protocol):
    observed = environment()
    before = ledger.verify()
    with pytest.raises(ValueError, match="checkout.*source"):
        ledger.create_run(protocol, {"environment": observed})
    assert ledger.verify() == before


def test_archive_replays_recorded_checkouts_without_observing_the_verifier_git(
    tmp_path, ledger, protocol, monkeypatch
):
    provenance = environment()
    source = source_manifest()["digest"]
    protocol = protocol.model_copy(
        update={"generation_code_digest": source, "analysis_digest": source}
    )
    run = ledger.create_run(protocol, {"environment": provenance})
    summary = ledger.summary(run)
    assert summary["generation_checkout"] == provenance["engine_checkout"]
    folder = tmp_path / "bundle"
    export = export_ledger_bundle(tmp_path / "ledger.sqlite", folder)
    checkout = export["analysis_checkout"]
    assert checkout["source_digest"] == source
    assert (
        json.loads((folder / "summaries.jsonl").read_bytes())["generation_checkout"]
        == (provenance["engine_checkout"])
    )

    def unexpected(*_args, **_kwargs):
        pytest.fail("Bundle replay must not consult the verifier's Git checkout")

    monkeypatch.setattr("graybench.ledger_bundle.capture_checkout", unexpected)
    verified = verify_ledger_bundle(folder, expected_manifest_digest=export["manifest_sha256"])
    assert verified["analysis_checkout"] == checkout

    path = folder / "manifest.json"
    manifest = json.loads(path.read_bytes())
    recorded = manifest.pop("analysis_checkout")
    path.write_bytes(canonical(manifest))
    assert "analysis_checkout" not in verify_ledger_bundle(folder)

    claimed = {**recorded, "dependency_sha256": {"uv.lock": "e" * 64}}
    if claimed["dependencies_match_commit"]:
        claimed["dependency_sha256"]["pyproject.toml"] = recorded["dependency_sha256"][
            "pyproject.toml"
        ]
    manifest["analysis_checkout"] = claimed
    path.write_bytes(canonical(manifest))
    with pytest.raises(ValueError, match="external anchor"):
        verify_ledger_bundle(folder, expected_manifest_digest=export["manifest_sha256"])

    recorded["source_digest"] = "f" * 64
    manifest["analysis_checkout"] = recorded
    path.write_bytes(canonical(manifest))
    with pytest.raises(ValueError, match="checkout.*source"):
        verify_ledger_bundle(folder)
