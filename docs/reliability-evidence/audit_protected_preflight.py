"""Audit frozen Protected preflight controls from sealed ledger exports."""

import argparse
import json
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from statistics import median

from graybench.ledger import Ledger
from graybench.ledger_bundle import verified_ledger_bundle_snapshot
from graybench.provenance import source_manifest


def digest(raw):
    return sha256(raw).hexdigest()


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def checked_json(path, expected):
    raw = path.read_bytes()
    require(digest(raw) == expected, f"Frozen file {path.name} differs")
    return json.loads(raw)


def audit_suite(folder, suite, binding, terminal):
    controls = checked_json(folder / f"{suite}-controls.json", binding["controls_sha256"])
    checked_json(folder / "setup.json", binding["setup_sha256"])
    checked_json(folder / "roster.json", binding["roster_audit_sha256"])
    verification = json.loads((folder / "verification.json").read_bytes())
    require(verification == terminal, "Suite terminal record differs from the overall record")
    run = binding["run_id"]
    before_raw = (folder / "before-result.json").read_bytes()
    before = json.loads(before_raw)
    anchor = json.loads((folder / "bundle-export.json").read_bytes())["manifest_sha256"]
    outcome_counts = Counter()
    control_kinds = Counter()
    value_outcomes = Counter()
    engine_times = []
    startup_rechecks = 0
    with (
        verified_ledger_bundle_snapshot(folder / "bundle", expected_manifest_digest=anchor) as (
            database,
            bundle,
        ),
        closing(Ledger(database, readonly=True)) as ledger,
    ):
        require(bundle["chain_head"] == verification["ledger_chain"], "Terminal chain differs")
        protocol = ledger.protocol(run)
        require(
            protocol.dataset_digest == binding["dataset_digest"]
            and protocol.judge_digest == binding["judge_digest"]
            and protocol.runtime_digest == binding["runtime_digest"],
            "Protocol differs from the frozen design",
        )
        require(
            bundle["runs"] == 1
            and bundle["judgments"] == 0
            and all(
                ledger.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
                for table in ("attempts", "generations", "judgments")
            )
            and ledger.summary(run)["pass_at_1"] is None,
            "Preflight ledger contains model activity or a model score",
        )
        status = ledger.sentinel_status(run)
        require(
            status["before"] == before["state"] == verification["state"] == "passed"
            and status["after"] == "pending"
            and status["plan_digest"] == before["plan_digest"] == binding["plan_digest"]
            and status["progress"] == {"before": binding["cases"], "after": 0}
            and status["controlled_tasks"] == binding["tasks"],
            "Expected a complete before-generation qualification",
        )
        rows = ledger.db.execute(
            "SELECT case_index, content FROM run_sentinel_receipts "
            "WHERE run_id=? AND phase='before' ORDER BY case_index",
            (run,),
        ).fetchall()
        require(len(rows) == len(controls) == binding["cases"], "Control count differs")
        cases_by_task = defaultdict(list)
        outcomes_by_case = {}
        for index, (stored, control) in enumerate(zip(rows, controls, strict=True)):
            envelope = ledger.blob(stored["content"])
            receipt = envelope["receipt"]
            observed = receipt["outcome"]
            require(
                stored["case_index"] == envelope["case_index"] == index
                and receipt["case_id"] == control["case_id"]
                and receipt["completion"] == control["completion"]
                and observed == control["expected"],
                f"Frozen control and verdict differ at index {index}",
            )
            cases_by_task[control["task_key"]].append(observed)
            outcomes_by_case[control["case_id"]] = observed
            outcome_counts[observed] += 1
            execution = receipt["evidence"].get("candidate_execution", {})
            if "case_receipts" not in execution:
                control_kinds["recipe"] += 1
                continue
            control_kinds["fresh_value"] += 1
            for case in execution["case_receipts"]:
                capture = case["capture"]
                value_outcomes[case["outcome"]] += 1
                startup_rechecks += "startup_recheck" in capture
                if "candidate_elapsed_ns" in capture:
                    engine_times.append(capture["candidate_elapsed_ns"])
        require(
            len(cases_by_task) == binding["tasks"]
            and set(cases_by_task) == set(protocol.task_keys)
            and all(sorted(outcomes) == ["fail", "pass"] for outcomes in cases_by_task.values())
            and all(key.startswith(f"{suite}/") for key in cases_by_task)
            and before["outcomes"] == outcomes_by_case
            and dict(outcome_counts) == verification["outcome_counts"]
            and verification["unexpected"] == {},
            "Expected one matched positive and negative control on each scheduled task",
        )
    return {
        "bundle_manifest_sha256": anchor,
        "seal_record_sha256": digest((folder / "verification.json").read_bytes()),
        "terminal_result_sha256": digest(before_raw),
        "run_id": run,
        "frozen_controls_sha256": binding["controls_sha256"],
        "plan_digest": binding["plan_digest"],
        "ledger_chain": bundle["chain_head"],
        "tasks": binding["tasks"],
        "controls": dict(outcome_counts),
        "control_kinds": dict(control_kinds),
        "fresh_value_case_outcomes": dict(value_outcomes),
        "fresh_value_startup_rechecks": startup_rechecks,
        "candidate_timed_case_count": len(engine_times),
        "candidate_median_elapsed_ns": int(median(engine_times)) if engine_times else None,
        "candidate_max_elapsed_ns": max(engine_times) if engine_times else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--design-sha256", required=True)
    args = parser.parse_args()
    root = args.directory
    design = checked_json(root / "design.json", args.design_sha256)
    expected_source = design["engine_source_digest"]
    require(source_manifest()["digest"] == expected_source, "Use the exact archived engine source")
    finished_raw = (root / "finished.json").read_bytes()
    finished = json.loads(finished_raw)
    require(
        set(design["suites"]) == set(finished["suites"]) == {"normal", "hard"},
        "Suite roster differs",
    )
    require(finished["provider_calls"] == 0, "Expected offline qualification")
    result = {
        "schema": "graybench_protected_preflight_evidence_v1",
        "engine_source_digest": expected_source,
        "design_sha256": args.design_sha256,
        "finish_record_sha256": digest(finished_raw),
        "evaluation_image": design["image"],
        "parser_image": design["parser_image"],
        "extraction": design["extraction"],
        "suites": {
            suite: audit_suite(root / suite, suite, bound, finished["suites"][suite])
            for suite, bound in sorted(design["suites"].items())
        },
        "provider_calls": 0,
        "publication_eligible": False,
    }
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
