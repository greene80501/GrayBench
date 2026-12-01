"""Replay archived Native candidates with an observed qiskit.Aer import failure."""

import argparse
import ast
import json
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from pathlib import Path

from audit_published_replication import IMAGE, WORKER_SHA256
from audit_task125_namespace import run_worker, same, write
from graybench.contracts import Generation
from graybench.datasets import load_suite
from graybench.identity import canonical
from graybench.ledger import Ledger
from graybench.native_assembly import native_payload
from graybench.provenance import source_manifest

AER_ERROR = "cannot import name 'Aer' from 'qiskit'"
SCHEMA = "graybench_native_loading_dependency_replay_v1"
GROUPS = ("hard/gemini", "hard/openai", "normal/gemini", "normal/openai")


def digest(raw):
    return sha256(raw).hexdigest()


def is_aer_error(record):
    return (
        record.get("phase") == "candidate"
        and record.get("exception_type") == "ImportError"
        and record.get("detail", "").startswith(AER_ERROR)
    )


def contains_root_aer_import(source):
    return any(
        isinstance(node, ast.ImportFrom)
        and node.level == 0
        and node.module == "qiskit"
        and any(alias.name == "Aer" for alias in node.names)
        for node in ast.walk(ast.parse(source))
    )


def freeze(archive, cache, receipt_path, runtime_path, worker):
    receipt_raw = receipt_path.read_bytes()
    receipt = json.loads(receipt_raw)
    same(tuple(sorted(receipt["runs"])), GROUPS, "Hosted evidence roster")
    same(digest(worker.read_bytes()), WORKER_SHA256, "Native worker bytes")
    runtime_raw = runtime_path.read_bytes()
    runtime = json.loads(runtime_raw)
    same(runtime["modern_image"], IMAGE, "Modern image")
    images = {name: runtime[f"{name}_image"] for name in ("modern", "legacy")}
    same(runtime["images"][images["legacy"]]["packages"]["qiskit"], "0.46.3", "Legacy Qiskit")
    same(runtime["images"][IMAGE]["packages"]["qiskit"], "2.4.2", "Modern Qiskit")
    same(
        runtime["images"][images["legacy"]]["python"],
        runtime["images"][IMAGE]["python"],
        "Shared Python release",
    )
    if images["legacy"] == IMAGE:
        raise ValueError("Runtime conditions must use distinct images")
    pinned = {
        suite: {task.public.task_id: task for task in load_suite(suite, cache)}
        for suite in ("normal", "hard")
    }
    payloads, cases, failure_types, sources, policies = {}, {}, {}, {}, {}
    for group in GROUPS:
        suite, model = group.split("/")
        path = archive / f"{suite}-{model}" / "ledger.sqlite"
        evidence = receipt["runs"][group]
        same(digest(path.read_bytes()), evidence["ledger_sha256"], f"{group} ledger bytes")
        sources[group] = evidence["ledger_sha256"]
        types = Counter()
        with closing(Ledger(path, readonly=True)) as ledger:
            same(ledger.verify()["chain_head"], evidence["chain_head"], f"{group} ledger head")
            ((run,),) = ledger.db.execute("SELECT id FROM runs").fetchall()
            protocol = ledger.protocol(run)
            same(protocol.model.model, evidence["model"], f"{group} model")
            policy = protocol.native_exception_policy
            same(policies.setdefault(suite, policy), policy, f"{suite} exception policy")
            rows = ledger.db.execute(
                "SELECT s.task_key,s.replicate,j.outcome,j.evidence,g.content FROM judgments j "
                "JOIN samples s ON s.id=j.sample_id JOIN generations g ON s.id=g.sample_id "
                "WHERE s.run_id=? AND j.judge_digest=? ORDER BY s.task_key,s.replicate",
                (run, protocol.judge_digest),
            )
            for row in rows:
                judgment = ledger.blob(row["evidence"])["judgment"]
                record = judgment.get("worker_result", {})
                if record.get("phase") != "candidate" or row["outcome"] != "candidate_error":
                    continue
                types[record["exception_type"]] += 1
                if not is_aer_error(record):
                    continue
                task = pinned[suite][row["task_key"].split("/", 1)[1]]
                manifest = judgment["manifest"]
                same(manifest["task_digest"], task.digest, "Pinned task identity")
                same(manifest["worker_sha256"], WORKER_SHA256, "Recorded worker")
                same(manifest["image"], IMAGE, "Recorded image")
                generation = Generation.model_validate_json(canonical(ledger.blob(row["content"])))
                payload = native_payload(task, generation.text, protocol.extraction)
                for field in ("code_sha256", "completion_sha256", "extraction_method"):
                    same(payload[field], judgment[field], f"Original {field}")
                same(contains_root_aer_import(payload["code"]), True, "Original root Aer import")
                payload["exception_policy"] = policy
                key = f"{group}/{task.public.task_id}/{row['replicate']}"
                payloads[key] = payload
                cases[key] = {
                    "payload_sha256": digest(canonical(payload)),
                    "generation_digest": row["content"],
                    "judgment_digest": row["evidence"],
                    "task_digest": task.digest,
                }
        expected = evidence["finish_by_judgment"]["ordinary_stop"].get("candidate", {})
        same(sum(types.values()), expected.get("candidate_error", 0), f"{group} loading errors")
        failure_types[group] = dict(types)
    for suite, tasks in pinned.items():
        task = tasks["qiskitHumanEval/0"]
        payload = native_payload(task, task.canonical_solution, "unique_entrypoint_fence_v4")
        payload["exception_policy"] = policies[suite]
        key = f"reference/{suite}"
        payloads[key] = payload
        cases[key] = {"payload_sha256": digest(canonical(payload)), "task_digest": task.digest}
    return (
        {
            "schema": SCHEMA,
            "source_digest": source_manifest()["digest"],
            "worker_sha256": WORKER_SHA256,
            "auditor_sha256": digest(Path(__file__).read_bytes().replace(b"\r\n", b"\n")),
            "runtime_sha256": digest(runtime_raw),
            "ledger_report_sha256": digest(receipt_raw),
            "ledger_sha256": sources,
            "loading_errors_by_group_and_type": failure_types,
            "images": images,
            "cases": cases,
        },
        payloads,
    )


def summarize(plan, observations):
    same(set(observations), set(plan["cases"]), "Complete comparison roster")
    counts = defaultdict(Counter)
    for key, pair in observations.items():
        same(set(pair), {"modern", "legacy"}, f"{key} runtime roster")
        modern, legacy = pair["modern"], pair["legacy"]
        for result in pair.values():
            same(result.get("completed"), True, "Worker terminal record")
            if result["status"] not in {"pass", "fail", "candidate_error", "infrastructure_error"}:
                raise ValueError(f"Unexpected outcome for {key}")
        if key.startswith("reference/"):
            same((modern["status"], legacy["status"]), ("pass", "pass"), f"{key} controls")
            continue
        same(is_aer_error(modern), True, f"{key} original import error")
        counts["legacy_outcomes"][legacy["status"]] += 1
        counts["legacy_stage"][legacy["phase"]] += 1
        counts["legacy_exception_type"][legacy.get("exception_type") or "none"] += 1
        counts["root_aer_import_error_reproduced"]["yes" if is_aer_error(legacy) else "no"] += 1
    return {
        "schema": SCHEMA,
        "plan_sha256": digest(canonical(plan)),
        "runtime_sha256": plan["runtime_sha256"],
        "observations_sha256": digest(canonical(observations)),
        "loading_errors_by_group_and_type": plan["loading_errors_by_group_and_type"],
        "same_candidate_and_test_pairs": len(observations) - 2,
        "positive_controls_passed_in_both_images": 2,
        **counts,
        "publication_eligible": False,
        "provider_requests": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "run", "verify"))
    for name in ("archive", "cache", "ledger_report", "runtime", "worker", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--plan-sha256")
    args = parser.parse_args()
    plan, payloads = freeze(args.archive, args.cache, args.ledger_report, args.runtime, args.worker)
    raw = canonical(plan)
    if args.mode == "plan":
        write(args.output / "plan.json", plan)
        print(digest(raw))
        return
    same(args.plan_sha256, digest(raw), "Frozen plan SHA-256")
    same((args.output / "plan.json").read_bytes(), raw, "Frozen plan")
    observed = args.output / "observations.json"
    if args.mode == "run":
        if observed.exists():
            raise FileExistsError(observed)
        records = {
            key: {
                name: run_worker(args.worker, payload, image=image, allow_infrastructure_error=True)
                for name, image in plan["images"].items()
            }
            for key, payload in payloads.items()
        }
        write(observed, records)
    else:
        records = json.loads(observed.read_bytes())
    print(json.dumps(summarize(plan, records), sort_keys=True))


if __name__ == "__main__":
    main()
