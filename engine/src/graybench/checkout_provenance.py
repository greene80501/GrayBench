"""Observe the engine checkout and compare raw bytes to a local Git commit."""

import hashlib
import os
import subprocess
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from graybench.fs_paths import executable_on_absolute_path
from graybench.identity import identity

FORMAT = "graybench-engine-checkout-v1"
DEPENDENCY_FILES = ("pyproject.toml", "uv.lock")
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Commit = Annotated[str, Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")]


class CheckoutObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    format: Literal["graybench-engine-checkout-v1"]
    source_digest: Sha256
    commit: Commit | None
    source_matches_commit: bool | None
    dependencies_match_commit: bool | None
    dependency_sha256: dict[Literal["pyproject.toml", "uv.lock"], Sha256]

    @model_validator(mode="after")
    def validate_commit_flags(self):
        flags = (self.source_matches_commit, self.dependencies_match_commit)
        if self.commit is None:
            if any(flag is not None for flag in flags):
                raise ValueError("Checkout matches require an observed commit")
        elif any(flag is None for flag in flags):
            raise ValueError("An observed checkout commit requires both match flags")
        if self.dependencies_match_commit and set(self.dependency_sha256) != set(DEPENDENCY_FILES):
            raise ValueError("Matching checkout dependencies require both file hashes")
        return self


def validate_checkout(record, source_digest: str) -> dict:
    observation = CheckoutObservation.model_validate(record)
    if observation.source_digest != source_digest:
        raise ValueError("Engine checkout source differs from the recorded source digest")
    return observation.model_dump(mode="json")


def checkout_from_context(context, source_digest: str) -> dict | None:
    environment = context.get("environment") if type(context) is dict else None
    if type(environment) is not dict or "engine_checkout" not in environment:
        return None
    return validate_checkout(environment["engine_checkout"], source_digest)


def _git(executable, directory, environment, *args):
    return subprocess.run(
        [
            executable,
            "--no-replace-objects",
            "--no-lazy-fetch",
            "--literal-pathspecs",
            "-C",
            str(directory),
            *args,
        ],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=3,
        check=True,
    ).stdout


def _committed_files(executable, package, dependency_paths):
    # Ignore inherited repository selection and redirects to other Git object stores.
    git_environment = {
        key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")
    }
    git_environment.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0")
    top = Path(
        _git(executable, package, git_environment, "rev-parse", "--show-toplevel")
        .decode("utf-8")
        .rstrip("\r\n")
    ).resolve(strict=True)
    commit = (
        _git(executable, top, git_environment, "rev-parse", "--verify", "HEAD^{commit}")
        .decode("ascii")
        .strip()
    )
    if len(commit) not in (40, 64) or any(ch not in "0123456789abcdef" for ch in commit):
        raise ValueError("Unexpected Git commit ID")
    prefix = package.relative_to(top).as_posix()
    dependency_names = {
        path.relative_to(top).as_posix(): name for name, path in dependency_paths.items()
    }
    listing = _git(
        executable,
        top,
        git_environment,
        "ls-tree",
        "-r",
        "-z",
        "--full-tree",
        commit,
        "--",
        prefix,
        *dependency_names,
    )
    sources, dependencies = {}, {}
    for entry in listing.decode("utf-8").split("\0"):
        if not entry:
            continue
        metadata, name = entry.split("\t", 1)
        mode, kind, blob = metadata.split()
        expected = blob if kind == "blob" and mode in {"100644", "100755"} else None
        if name in dependency_names:
            dependencies[dependency_names[name]] = expected
        elif name.startswith(prefix + "/") and Path(name).match("*.py"):
            sources[name[len(prefix) + 1 :]] = expected
    return commit, sources, dependencies


def _file_bytes(path):
    try:
        return path.read_bytes() if not path.is_symlink() and path.is_file() else None
    except OSError:
        return None


def _blob_id(data, commit):
    algorithm = "sha1" if len(commit) == 40 else "sha256"
    hasher = hashlib.new(algorithm, usedforsecurity=False)
    hasher.update(f"blob {len(data)}\0".encode("ascii"))
    hasher.update(data)
    return hasher.hexdigest()


def _tree_matches(expected, observed, commit):
    return expected.keys() == observed.keys() and all(
        data is not None and _blob_id(data, commit) == expected[name]
        for name, data in observed.items()
    )


def capture_checkout(source, *, package: Path) -> dict:
    """Record actual lock-file hashes and only label the checked bytes as matched."""
    package = package.resolve()
    record = {
        "format": FORMAT,
        "source_digest": source["digest"],
        "commit": None,
        "source_matches_commit": None,
        "dependencies_match_commit": None,
        "dependency_sha256": {},
    }
    if package.parent.name != "src":
        return record  # Installed package rather than a source checkout.
    paths = {name: package.parents[1] / name for name in DEPENDENCY_FILES}
    dependencies = {name: _file_bytes(path) for name, path in paths.items()}
    record["dependency_sha256"] = {
        name: hashlib.sha256(data).hexdigest()
        for name, data in dependencies.items()
        if data is not None
    }
    if not (executable := executable_on_absolute_path("git")):
        return record
    try:
        commit, tree_sources, tree_dependencies = _committed_files(executable, package, paths)
    except (OSError, ValueError, subprocess.SubprocessError):
        return record
    if not tree_sources:
        return record  # The enclosing Git commit has no tracked engine sources.
    sources = {
        path.relative_to(package).as_posix(): _file_bytes(path) for path in package.rglob("*.py")
    }
    observed_source = {
        name: hashlib.sha256(data).hexdigest() for name, data in sources.items() if data is not None
    }
    record["commit"] = commit
    record["source_matches_commit"] = identity(observed_source) == source[
        "digest"
    ] and _tree_matches(tree_sources, sources, commit)
    record["dependencies_match_commit"] = _tree_matches(tree_dependencies, dependencies, commit)
    return validate_checkout(record, source["digest"])
