# Admission review packet for the offline plans

Build the packet from the separate Protected Normal and Hard setups in the
[walkthrough](../../README.md#prepare-a-plan). The builder checks that each
setup uses the current engine, the exact pinned suite, and the corresponding
slice of the condition map. The checked-in map is the default. From `engine/`, choose a fresh output
directory under an existing parent.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/build_current_admission_review.py CACHE PROTECTED_NORMAL.json PROTECTED_HARD.json REVIEW_PACKET
uv run --locked --extra dataset --extra qiskit graybench admission-bundle-verify REVIEW_PACKET CACHE
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/build_current_admission_review.py CACHE PROTECTED_NORMAL.json PROTECTED_HARD.json REVIEW_PACKET --check
```

`coverage.json` records the original and routed public tasks, frozen
cohort identities, known findings and open admission requirements. It accounts for
each of the 302 pinned records, including the 16 external-service exclusions.
The structured value contracts can be inspected alongside the ordered calls
in `private-cases.json`. `review-target.json` binds those calls and their
judge manifests to the exact admission bundle. The private roster includes the
coverage file's SHA-256. The `--check` replay verifies all generated files,
including coverage. The packet excludes model identities, provider settings,
and model answers.

Use the [signed review procedure](signed-admission-reviews.md#prepare-and-verify-an-assessment)
with `review-target.json` and supply the bound `private-cases.json` when
verifying assessments. Share the call packet only with authorized reviewers.
Reviewers can inspect contract scope and call coverage before requirement
links, fresh control logs, and release decisions are available. The case
target covers the structured value conditions. Other Protected score
conditions have public task and judge bindings in the coverage report and
still need their own case and control evidence.

## Inspect recipe oracles

Add `--include-recipe-oracles` when building a packet for reviewers who need
to inspect the recipe-routed tasks. Use the same flag with `--check` to
rebuild and compare that packet. Set `PRIVATE_REVIEW_DIR` to an existing
access-controlled directory outside the checkout.

```sh
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/build_current_admission_review.py CACHE PROTECTED_NORMAL.json PROTECTED_HARD.json "$PRIVATE_REVIEW_DIR/recipe-packet" --include-recipe-oracles
uv run --locked --extra dataset --extra qiskit python ../docs/reliability-evidence/build_current_admission_review.py CACHE PROTECTED_NORMAL.json PROTECTED_HARD.json "$PRIVATE_REVIEW_DIR/recipe-packet" --include-recipe-oracles --check
```

Each entry in `private-recipe-oracles.json` contains the trusted input and
exact judge manifest for one recipe-routed task. Its judge digest matches
the coverage row. For the file-artifact recipe, the trusted payload is
empty and the manifest identifies the oracle and parser runtime. Inspect
its implementation at the bound source revision. [File-artifact judge](../../engine/src/graybench/file_judge.py)

Use the file hash in `report.json` to identify the recipe artifact.
Distribute it only to authorized reviewers. The
[signed recipe procedure](signed-admission-reviews.md#assess-recipe-tasks)
binds this artifact in each reviewer’s assessment. Requirement-to-test
mapping and isolated controls remain part of qualification.

The Gemini and Ollama development setups reproduced all 12 files byte
for byte. The recipe artifact binds 260 trusted test payloads and two
file-artifact oracles. Replay rejected a change to one trusted test and
verified the earlier 11-file packet with the default options. The focused
regression passed 13 tests. The recipe artifact SHA-256 is
`96ad5419178ba19fc32a7c9837a261a54c042483839bf5b540e3a4f4f33a9d08`.

The builder replays the [archived control logs](artifacts/admission-task139-current-2026-10-06/README.md)
with their original source identities. All cards remain pending admission.
The build loads pinned tasks and judge configurations without running
candidate code or calling model providers.

For a study that froze a different judge configuration, pass
`--condition-map FROZEN_CONDITIONS.json` when building and replaying the packet.
The file must cover both offline suites. The builder checks each plan against
its exact slice and records the file's SHA-256 in `coverage.json`. Preserve
that file alongside the two plans so another reviewer can reproduce the packet.

The portable packet records hashes of the committed review tools. On Windows,
export the recorded commit with LF line endings before checking those hashes.
These Git options apply to the export command.

```sh
git -c core.autocrlf=false -c core.eol=lf archive --format=tar --output=graybench-review-source.tar COMMIT
```

## Reproduction

The two full offline plans account for 286 tasks and 16 external-service
exclusions. The target replay verified 3,840 calls across 24 value cards.
The other 262 configured tasks retain their own public task and judge identities
in coverage. Its structural blockers describe the unsigned inventory cards.
The 82 archived controls yielded zero bindings to the current engine source.

Two same-host runs using different Ollama fixture model IDs reproduced all
11 files byte for byte. A swapped suite and a changed private call with a
recomputed individual digest were both rejected. The focused regression
passed 54 tests.

| Evidence | SHA-256 |
| --- | --- |
| Engine source | `b624f586bec90c819463bd5640d12fccfb543f9fca33e3a78438789712f75703` |
| Coverage | `7d809dad26700859d394f7ead623ddcfb83e0ec7b5684f534ae1befab68e2155` |
| Private roster | `2ba954ae4f8c572b6c36010fef4b95fbc76c358163f728793a43a0d9fd9f62cc` |
| Unsigned review target | `a914de08b289d011eea758a4bd194287fbdf4eef6e9f41ac0faef659e58eb7b3` |
| Focused regression JUnit | `ab03f2c938a8552c7ee34c2126065bc1051eb220fbd3a292bc818dc39ac0e4da` |
