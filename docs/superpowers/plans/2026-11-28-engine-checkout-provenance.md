# Record the engine revision behind archived runs

Capture the local Git commit alongside the existing SHA-256 source
manifest. Compare the exact Python file roster and bytes against that
commit. Hash `pyproject.toml` and `uv.lock` and record separately
whether both dependency files match the commit.

- [x] Inspect Git using local, read-only plumbing. Report unavailable
  metadata for an installed distribution or a checkout Git cannot read.
- [x] Capture the observation at run creation and project it into
  summaries. Record the analysis checkout in new ledger exports.
- [x] Verify archive replay binds the observation to the recorded
  source digest and works independently of the verifier's Git state.
- [x] Exercise clean, modified and missing files and an actual bundle
  export. Preserve historical exports and existing host-resume checks.

The targeted offline regression passed 173 tests with seven skips.
It exercised SHA-1 and SHA-256 Git repositories, dirty Python and
lock files, Git-free replay, malformed run metadata, and anchored
manifest checks.
