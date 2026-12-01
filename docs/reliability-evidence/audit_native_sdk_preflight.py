"""Check every frozen Native reference and negative control on a second SDK."""

import argparse
import json
import subprocess
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from pathlib import Path

from audit_published_replication import IMAGE, WORKER_SHA256
from audit_task125_namespace import run_worker, same, write
from graybench.identity import canonical
from graybench.ledger import Ledger
from graybench.ledger_bundle import verified_ledger_bundle_snapshot
from graybench.native_assembly import native_payload
from graybench.native_campaign import NativeCampaignSetup
from graybench.native_cohort import task_key
from graybench.provenance import source_manifest

SCHEMA = "graybench_native_sdk_reference_preflight_v1"
SUITES = ("hard", "normal")
OUTCOMES = {"pass", "fail", "candidate_error", "infrastructure_error", "unresolved"}


def digest(raw):
    return sha256(raw).hexdigest()


def read(path, expected=None):
    raw = path.read_bytes()
    if expected is not None:
        same(digest(raw), expected, f"Digest of {path.name}")
    return json.loads(raw)


def suite_payloads(sealed, cache, suite, design, audited):
    folder = sealed / suite
    run = design["run_id"]
    setup_raw = (folder / "setup.json").read_bytes()
    same(digest(setup_raw), design["setup_sha256"], "Frozen setup")
    setup = NativeCampaignSetup.model_validate_json(setup_raw)
    tasks = {task_key(task): task for task in setup.tasks(cache)}
    controls = read(sealed / f"{suite}-controls.json", design["controls_sha256"])
    same(len(tasks), 143, f"{suite} offline tasks")
    same(len(controls), 286, f"{suite} controls")
    same(
        read(folder / "bundle-export.json")["manifest_sha256"],
        audited["bundle_manifest_sha256"],
        "Sealed modern bundle",
    )
    with (
        verified_ledger_bundle_snapshot(
            folder / "bundle", expected_manifest_digest=audited["bundle_manifest_sha256"]
        ) as (db, bundle),
        closing(Ledger(db, readonly=True)) as ledger,
    ):
        same(bundle["chain_head"], audited["ledger_chain"], "Modern control ledger head")
        same(bundle["runs"], 1, "Modern control run count")
        same(bundle["judgments"], 0, "Modern model verdict count")
        same(ledger.protocol(run), setup.protocol, "Modern saved protocol")
        rows = ledger.db.execute(
            "SELECT case_index,content FROM run_sentinel_receipts "
            "WHERE run_id=? AND phase='before' ORDER BY case_index",
            (run,),
        )
        coverage = defaultdict(list)
        records = []
        for index, (row, control) in enumerate(zip(rows, controls, strict=True)):
            envelope = ledger.blob(row["content"])
            receipt = envelope["receipt"]
            same(row["case_index"], index, "Frozen slot index")
            same(receipt["case_id"], control["case_id"], "Frozen slot identity")
            same(receipt["completion"], control["completion"], "Frozen completion")
            same(receipt["outcome"], control["expected"], "Modern control verdict")
            evidence = receipt["evidence"]
            manifest = evidence["manifest"]
            task = tasks[control["task_key"]]
            same(manifest["task_digest"], task.digest, "Modern task identity")
            same(manifest["image"], IMAGE, "Modern worker image")
            same(manifest["worker_sha256"], WORKER_SHA256, "Modern worker identity")
            payload = native_payload(task, receipt["completion"], setup.protocol.extraction)
            for key in ("code_sha256", "completion_sha256", "extraction_method"):
                same(payload[key], evidence[key], f"Modern {key}")
            payload["exception_policy"] = setup.cohort.exception_policy
            coverage[control["task_key"]].append(control["expected"])
            records.append(
                (
                    {
                        "case_id": f"{suite}/{receipt['case_id']}",
                        "task_key": control["task_key"],
                        "expected": control["expected"],
                        "modern_receipt": row["content"],
                        "payload_sha256": digest(canonical(payload)),
                    },
                    payload,
                )
            )
        same(set(coverage), set(tasks), "Modern control task coverage")
        if any(sorted(outcomes) != ["fail", "pass"] for outcomes in coverage.values()):
            raise ValueError("Each task must have one positive and one negative control")
    return records


def freeze(sealed, cache, receipt, runtime, worker, parallel):
    audited = read(receipt)
    design = read(sealed / "design.json", audited["design_sha256"])
    same(design["engine_source_digest"], audited["engine_source_digest"], "Modern engine")
    same(source_manifest()["digest"], audited["engine_source_digest"], "Archived engine source")
    same(audited["image"], IMAGE, "Modern sealed image")
    same(digest(worker.read_bytes()), WORKER_SHA256, "Worker file")
    environments = read(runtime)
    same(environments["modern_image"], IMAGE, "Modern reference image")
    legacy = environments["legacy_image"]
    same(environments["images"][legacy]["packages"]["qiskit"], "0.46.3", "Legacy Qiskit")
    same(
        environments["images"][legacy]["python"],
        environments["images"][IMAGE]["python"],
        "Shared Python version",
    )
    rows = [
        row
        for suite in SUITES
        for row in suite_payloads(
            sealed, cache, suite, design["suites"][suite], audited["suites"][suite]
        )
    ]
    roster, payloads = zip(*rows, strict=True)
    return (
        {
            "schema": SCHEMA,
            "source_digest": source_manifest()["digest"],
            "auditor_sha256": digest(Path(__file__).read_bytes().replace(b"\r\n", b"\n")),
            "worker_sha256": WORKER_SHA256,
            "modern_evidence_sha256": digest(receipt.read_bytes()),
            "sdk_runtime_sha256": digest(runtime.read_bytes()),
            "modern_image": IMAGE,
            "legacy_image": legacy,
            "parallel": parallel,
            "cases": roster,
        },
        payloads,
    )


def summarize(plan, output):
    files = sorted(output.glob("case-*.json"))
    same(len(files), len(plan["cases"]), "Legacy receipt roster length")
    summaries = {}
    for suite in SUITES:
        summaries[suite] = {
            "expected_and_observed": Counter(),
            "reference_failure_phases": Counter(),
            "reference_exception_types": Counter(),
            "unexpected": {},
        }
    receipts = []
    for index, (file, case) in enumerate(zip(files, plan["cases"], strict=True)):
        same(file.name, f"case-{index:04d}.json", "Legacy receipt filename")
        raw = file.read_bytes()
        row = json.loads(raw)
        same(row["index"], index, "Legacy slot index")
        same(row["case"], case, "Legacy receipt bound case")
        same(row["image"], plan["legacy_image"], "Legacy receipt image")
        report = row["observed"]
        outcome = report["status"]
        if outcome not in OUTCOMES or (outcome != "unresolved" and not report.get("completed")):
            raise ValueError("Invalid legacy worker result")
        receipts.append(digest(raw))
        expected = case["expected"]
        suite, _ = case["task_key"].split("/", 1)
        result = summaries[suite]
        result["expected_and_observed"][f"{expected}/{outcome}"] += 1
        if expected == outcome:
            continue
        phase = report["phase"]
        exception = report.get("exception_type")
        if expected == "pass":
            result["reference_failure_phases"][phase] += 1
            result["reference_exception_types"][exception or "none"] += 1
        result["unexpected"][case["task_key"]] = {
            **result["unexpected"].get(case["task_key"], {}),
            expected: {"status": outcome, "phase": phase, "exception_type": exception},
        }
    return {
        "schema": SCHEMA,
        "cases": len(receipts),
        "provider_requests": 0,
        "publication_eligible": False,
        "modern_reference_gate": "passed",
        "legacy_reference_gate": "blocked"
        if any(row["unexpected"] for row in summaries.values())
        else "passed",
        "receipts_sha256": digest(canonical(receipts)),
        "plan_sha256": digest(canonical(plan)),
        "suites": summaries,
    }


def run_legacy(plan, payloads, worker, output):
    write(output / "started.json", {"plan_sha256": digest(canonical(plan))})
    image = plan["legacy_image"]

    def evaluate(item):
        index, payload = item
        case = plan["cases"][index]
        try:
            observed = run_worker(worker, payload, image=image, allow_infrastructure_error=True)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            observed = {
                "status": "unresolved",
                "phase": "worker",
                "exception_type": type(exc).__name__,
            }
        write(
            output / f"case-{index:04d}.json",
            {"index": index, "image": image, "case": case, "observed": observed},
        )

    with ThreadPoolExecutor(max_workers=plan["parallel"]) as pool:
        for _ in pool.map(evaluate, enumerate(payloads)):
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "run", "verify"))
    for name in ("sealed", "cache", "receipt", "runtime", "worker", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--parallel", type=int, choices=(1, 2, 3, 4), default=3)
    parser.add_argument("--plan-sha256")
    args = parser.parse_args()
    plan, payloads = freeze(
        args.sealed, args.cache, args.receipt, args.runtime, args.worker, args.parallel
    )
    raw = canonical(plan)
    sha = digest(raw)
    if args.mode == "plan":
        write(args.output / "plan.json", plan)
        print(sha)
        return
    same(args.plan_sha256, sha, "Frozen SDK preflight plan digest")
    same((args.output / "plan.json").read_bytes(), raw, "Frozen SDK preflight plan bytes")
    if args.mode == "run":
        run_legacy(plan, payloads, args.worker, args.output)
    report = summarize(plan, args.output)
    if args.mode == "run":
        write(args.output / "finished.json", report)
    else:
        same((args.output / "finished.json").read_bytes(), canonical(report), "Frozen report")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
