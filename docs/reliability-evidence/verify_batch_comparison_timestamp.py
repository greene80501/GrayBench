"""Check a signed batch comparison plan against two sealed ledger bundles."""

import argparse
import re
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from pathlib import Path

from graybench.batch_journal import BatchJournal
from graybench.batch_pair import (
    BatchPairPlan,
    BatchPairReadiness,
    _bound_members,
    _check_commitment,
    _readiness,
)
from graybench.bundle_signature import read_regular_file
from graybench.fs_paths import executable_on_absolute_path
from graybench.identity import canonical, identity
from graybench.ledger import Ledger, StateError
from graybench.ledger_bundle import verified_ledger_bundle_snapshot
from verify_comparison_timestamp import timestamp_ordering, verify_timestamp

from graybench.cli import _batch_pair_tasks


def first_recorded_dispatch(db, run):
    rows = db.execute(
        "SELECT recorded_at FROM batch_job_steps WHERE stage='claimed' AND run_id=? "
        "UNION ALL SELECT created_at FROM batch_input_steps WHERE stage='claimed' AND run_id=?",
        (run, run),
    )
    stamps = [datetime.fromisoformat(value) for (value,) in rows]
    if any(value.utcoffset() is None for value in stamps):
        raise StateError("Recorded batch dispatch requires a timezone-aware clock")
    first = min(stamps, default=None)
    return first.astimezone(UTC) if first is not None else None


def verify_batch_preregistration(
    plan_bytes,
    receipt,
    query,
    trusted_ca,
    executable,
    left,
    left_anchor,
    right,
    right_anchor,
    *,
    cache,
):
    if type(query) is not bytes or not query:
        raise ValueError("Batch timestamp verification requires the original nonce-bearing query")
    paths = (left, right)
    anchors = (left_anchor, right_anchor)
    if any(
        type(anchor) is not str or not re.fullmatch(r"[0-9a-f]{64}", anchor) for anchor in anchors
    ):
        raise ValueError("Both sealed bundles require their external anchor")
    plan = BatchPairPlan.model_validate_json(plan_bytes)
    if canonical(plan.model_dump(mode="json")) != plan_bytes:
        raise ValueError("Use the exact canonical batch comparison plan")
    stamp = verify_timestamp(plan_bytes, receipt, trusted_ca, executable, query=query)
    reports, rows, witnesses, dispatches = [], [], [], []
    journals, archives = [], []
    with ExitStack() as resources:
        for path, anchor in zip(paths, anchors, strict=True):
            database, evidence = resources.enter_context(
                verified_ledger_bundle_snapshot(path, expected_manifest_digest=anchor)
            )
            book = resources.enter_context(closing(Ledger(database, readonly=True)))
            book.db.execute("BEGIN")
            journals.append(BatchJournal(book))
            archives.append(evidence)
        tasks = _batch_pair_tasks(journals[0].ledger, plan.comparison.left_roster.run_id, cache)
        members = _bound_members(plan, *journals, tasks)
        for (journal, registration, side), anchor, evidence in zip(
            members, anchors, archives, strict=True
        ):
            run = registration.roster.run_id
            row = _check_commitment(plan, journal, registration, side, required=True)
            rows.append(row)
            witnesses.append(_readiness(journal, run))
            first = first_recorded_dispatch(journal.ledger.db, run)
            if first is not None:
                dispatches.append(first)
            reports.append(
                {
                    "side": side,
                    "run_id": run,
                    "registration_digest": registration.digest,
                    "manifest_sha256": anchor,
                    "ledger_chain_head": evidence["chain_head"],
                    "first_recorded_dispatch_utc": first.isoformat() if first is not None else None,
                }
            )
    witness = BatchPairReadiness(
        plan_digest=plan.digest,
        left_commitment=identity(dict(rows[0])),
        right_commitment=identity(dict(rows[1])),
    ).model_dump(mode="json")
    if any(entry != witness for entry in witnesses):
        raise StateError("Both sealed archives must attest to the signed batch pair")
    first = min(dispatches, default=None)
    commitments = [datetime.fromisoformat(row["recorded_at"]) for row in rows]
    if any(value.utcoffset() is None for value in commitments):
        raise StateError("Recorded batch commitment requires a timezone-aware clock")
    if first is not None and max(commitments) >= first:
        raise StateError("Both batch commitments must precede the earliest recorded dispatch")
    return {
        "method": "batch-comparison-timestamp-verification-v1",
        "plan_digest": plan.digest,
        "timestamp": stamp,
        **timestamp_ordering(stamp, first, event="dispatch", plural="dispatches"),
        "ordering_basis": "trusted timestamp compared against verified ledger clock records",
        "runs": reports,
        "publication_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("plan", "left_bundle", "right_bundle", "cache"):
        parser.add_argument(name, type=Path)
    for name in ("receipt", "query", "trusted-ca"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    for side in ("left", "right"):
        parser.add_argument(f"--{side}-manifest-sha256", required=True)
    parser.add_argument("--openssl")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    executable = args.openssl or executable_on_absolute_path("openssl")
    if executable is None:
        parser.error("Supply --openssl with the absolute path to OpenSSL")
    report = verify_batch_preregistration(
        read_regular_file(args.plan, limit=8 * 1024**2, label="Batch comparison plan"),
        read_regular_file(args.receipt, limit=1024**2, label="Timestamp response"),
        read_regular_file(args.query, limit=64 * 1024, label="Timestamp query"),
        read_regular_file(args.trusted_ca, limit=1024**2, label="TSA trust policy and CRLs"),
        executable,
        args.left_bundle,
        args.left_manifest_sha256,
        args.right_bundle,
        args.right_manifest_sha256,
        cache=args.cache,
    )
    if args.output is not None:
        with args.output.open("xb") as stream:
            stream.write(canonical(report))
    print(canonical(report).decode("utf-8"))


if __name__ == "__main__":
    main()
