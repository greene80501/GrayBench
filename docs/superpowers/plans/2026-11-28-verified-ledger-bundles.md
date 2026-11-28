# Verified ledger bundles implementation plan

**Goal:** Export an entire GrayBench ledger as a portable verified snapshot,
including unfinished runs and the exact saved judgments.

**Architecture:** `ledger-bundle LEDGER OUTPUT` pins one read transaction and
uses SQLite backup to capture committed state, including WAL data. Reports come
from that copy. Export a portable SQLite file, readable run summaries and
judgment JSON Lines, then write a canonical manifest last. The destination is
exclusive. The verifier requires the exact file roster, checks file hashes and
the ledger, and replays both projections with the matching engine source.
An optional externally retained manifest digest anchors the bundle bytes.
The export concerns all present runs and artifacts in the input ledger.

**Tech stack:** Python 3.12, SQLite, the existing GrayBench ledger and canonical
JSON, pytest.

- [x] Establish snapshot and CLI behavior with a live WAL ledger, a scored
  and an unfinished run, exact retained evidence, and a second write after
  export. Verify the export leaves the source chain intact.
- [x] Implement bundle creation and replay using the existing ledger.
  Require exact filenames, regular files, no SQLite sidecars, strict manifest
  bytes, file hashes and replayed summaries and judgments. Reject overwritten
  destinations, tampered projections, and an incorrect external anchor.
- [x] Verify corruption and interruption produce a visible incomplete bundle
  or a refusal. Preserve both the original ledger and any completed bundle.
- [x] Run focused and full regression tests and obtain read-only code review.
  Reproduce a sample export with staged Aer evidence and publish verification
  results to the draft PR. Export and verification are local operations. They
  do not certify the benchmark or authenticate an unsigned source ledger.
