# Portable ledger bundles

```sh
graybench ledger-bundle LEDGER.sqlite NEW_DIRECTORY
graybench ledger-bundle-verify NEW_DIRECTORY --expected-manifest-digest MANIFEST_SHA256
```

Export takes one committed snapshot of the source ledger, including committed
WAL records. The output directory must be new. The source is opened read-only
and its schema is preserved. The output database uses rollback-journal mode
and can be opened independently of the source. The manifest is published
after the database and reports are written.
[SQLite Online Backup API](https://www.sqlite.org/backup.html)

| File | Contents |
| --- | --- |
| `ledger.sqlite` | All runs, requests, attempts, responses, evidence blobs, and events in the snapshot |
| `summaries.jsonl` | One current run summary per run, including incomplete and unscored runs |
| `judgments.jsonl` | Every saved judgment under every recorded judge digest, with its exact evidence |
| `manifest.json` | Format, engine source digest, row counts, ledger verification result, and the size and SHA-256 of each other file |

Verification checks the exact file roster, SQLite integrity, event chain and
ledger row bindings. It replays the database from a temporary copy of the
hashed bytes and reproduces both JSON Lines reports in stable order. It also
checks the bytes consumed during replay against the manifest. The temporary
directory needs room for one database copy. Each command performs a local
data operation with zero model requests.

Use the engine revision that matches the recorded analysis source digest to
replay a bundle. An older run retains its original evidence and protocol.
When the export engine differs from the run's frozen analysis source, its
summary reports the mismatch and withholds the score. Keep earlier reported
scores with their original source and evidence.

The returned manifest SHA-256 can be retained independently and supplied to
the verifier. Without a separately trusted digest, verification checks internal
consistency. A SHA-256 match verifies the bytes against that baseline.
Signer identity requires separate evidence. Sharing the **entire ledger**
bundle shares its requests, responses, metadata and evidence.

The [local verification record](verification.json) covers four staged Task 14
controls. Both normal and hard recorded the expected pass for a canonical
Bell preparation and fail for a wrong relative phase. The two passing bundles
replayed 200 ordered Aer observations in total. All four replayed their
saved summaries and judgments against the exported manifest digests. The
records came from a separate host judge process and authored candidate data.
Docker isolation, live provider conformance and benchmark score admission
remain separate requirements.

The focused bundle and ledger tests passed 35 cases. The full offline engine
suite passed 1,929 cases, with 297 skips and 48 Qiskit deprecation warnings.
The record also includes a commit during the backup and a verified export
of an older schema whose source file was unchanged.

Set `GRAYBENCH_TEST_SAMPLER_PYTHON` to the Python executable with the pinned
Qiskit 2.4.2, Aer 0.17.0 and IBM Runtime 0.45.0 packages. From `engine/` with
the locked development dependencies installed and `GRAYBENCH_TEST_CACHE`
pointing to the pinned dataset cache, run the four controls with:

```sh
python -m pytest -q tests/test_task14_shot_capture.py -k staged_worker --basetemp NEW_TEST_OUTPUT
```

Each case writes a `ledger.sqlite` under `NEW_TEST_OUTPUT`. Apply the two
bundle commands above to those files. The new runs have their own identities
and manifest digests. The proof record retains the identities of the four
local exports from this check.
