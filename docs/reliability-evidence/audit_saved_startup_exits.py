"""Find causes of closed-channel verdicts without changing the frozen judgment."""

import argparse
import ast
import json
import re
import warnings
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from threading import local
from unittest.mock import patch

from compare_saved_answers import load_side

from graybench.campaign_runner import bind_campaign_runtime
from graybench.extraction import extract
from graybench.identity import canonical
from graybench.mixed_task_conditions import task_key
from graybench.sandbox import Candidate, CandidateError
from graybench.saved_answer_judging import _bind_saved_answers, _inspect_saved_answers

CLOSED = "Candidate exited before returning a value"
FRAME = re.compile(r'File "candidate\.py", line ([0-9]+), in <module>')
EXCEPTION = re.compile(r"^([A-Za-z._]+(?:Error|Exception)):")
SYMBOL = re.compile(r"^ImportError: cannot import name '([\w.]+)' from '([\w.]+)'")
MODULE = re.compile(r"^ModuleNotFoundError: No module named '([\w.]+)'")
NAME = re.compile(r"^NameError: name '([\w.]+)' is not defined")


def innermost(judgment):
    while isinstance(judgment.get("inner"), dict):
        judgment = judgment["inner"]
    return judgment


def case_records(stage, archives, cache, runtime, resources):
    scopes = {}
    jobs = {}
    for provider, expected in (("openai", 200), ("gemini", 2)):
        plan, setup, tasks = load_side(
            stage / f"{provider}-standard-pauli-plan.json",
            stage / f"{provider}-standard-pauli-setup.json",
            cache,
        )
        public = {task_key(task): task.public for task in tasks}
        archive = archives / f"protected-normal-{provider}-bundle" / "ledger.sqlite"
        roster, read, judges, evaluate = resources.enter_context(
            _bind_saved_answers(plan, archive, setup, tasks, cache, docker=runtime)
        )
        path = stage / f"{provider}-standard-pauli-evidence.jsonl"
        report = _inspect_saved_answers(plan, path, roster, read, judges)
        if not report["evidence_complete"] or report["judged_samples"] != 429:
            raise ValueError(f"Incomplete current comparison evidence for {provider}")
        cases = {}
        for line in path.read_bytes().splitlines():
            row = json.loads(line)
            event = row["event"]
            if event["kind"] != "result" or event["outcome"] != "candidate_error":
                continue
            evidence = innermost(event["evidence"]["judgment"])
            if evidence.get("detail") != CLOSED:
                continue
            if evidence["calls"] != 1 or evidence["candidate_bootstrap_seconds"] is not None:
                raise ValueError("Archived closed channel differs from startup observations")
            slot = roster[event["task_key"]]
            raw = read(slot)
            parsed = extract(raw, public[slot.task_key], setup.protocol.extraction)
            if (
                parsed.error
                or sha256(parsed.code.encode()).hexdigest() != evidence["extracted_code_sha256"]
            ):
                raise ValueError("Archived extraction differs from its original evidence")
            with warnings.catch_warnings(action="ignore", category=SyntaxWarning):
                tree = ast.parse(parsed.code)
            cases[slot.sample_id] = {
                "task_key": slot.task_key,
                "replicate": slot.replicate,
                "completion_sha256": event["evidence"]["completion_sha256"],
                "extracted_code_sha256": evidence["extracted_code_sha256"],
                "archived_verdict_event": row["digest"],
            }
            jobs[provider, slot.sample_id] = (slot.task_key, raw, tree, evaluate)
        if len(cases) != expected:
            raise ValueError(f"Unexpected closed-channel roster for {provider}")
        scopes[provider] = {
            "model": setup.protocol.model.model,
            "plan_digest": plan.digest,
            "evidence_sha256": report["evidence_sha256"],
            "cases": cases,
        }
    return {
        "schema": "protected-normal-candidate-startup-diagnostic-v1",
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "scopes": scopes,
    }, jobs


def characterize(capture, tree):
    stderr = capture.pop("stderr")
    lines = stderr.decode(errors="replace").splitlines()
    frames = [(int(m[1]), i) for i, s in enumerate(lines) if (m := FRAME.search(s))]
    excepts = [(m[1], s, i) for i, s in enumerate(lines) if (m := EXCEPTION.match(s))]
    capture["stderr_sha256"] = sha256(stderr).hexdigest()
    if not frames or not excepts or frames[-1][1] >= excepts[-1][2]:
        return {**capture, "cause": "unclassified_startup_exit"}
    line = frames[-1][0]
    kind, text, _ = excepts[-1]
    stmt = next((n for n in tree.body if n.lineno <= line <= n.end_lineno), None)
    result = {
        **capture,
        "cause": "other_python_exception",
        "exception_type": kind,
        "candidate_line": line,
    }
    if found := SYMBOL.match(text):
        imported = (
            isinstance(stmt, ast.ImportFrom)
            and stmt.module == found[2]
            and any(alias.name == found[1] for alias in stmt.names)
        )
        result.update(cause="unavailable_symbol", module=found[2], symbol=found[1], direct=imported)
    elif found := MODULE.match(text):
        imported = (isinstance(stmt, ast.ImportFrom) and stmt.module == found[1]) or (
            isinstance(stmt, ast.Import) and any(alias.name == found[1] for alias in stmt.names)
        )
        result.update(cause="unavailable_module", module=found[1], direct=imported)
    elif found := NAME.match(text):
        result.update(cause="undefined_name", symbol=found[1], direct=False)
    return result


def run_diagnostic(jobs, plan, out):
    current = local()
    closer = Candidate._close_after_failure

    def observe(candidate, failure):
        if isinstance(failure, CandidateError) and str(failure) == CLOSED:
            for reader in candidate.readers:
                reader.join(timeout=2)
            current.capture = {
                "exit_code": candidate.process.returncode,
                "stderr": bytes(candidate.stderr),
                "truncated": candidate.exceeded.is_set(),
            }
        return closer(candidate, failure)

    def replay(item):
        (provider, sample), (task, text, tree, evaluate) = item
        current.capture = None
        result = evaluate(task, text)
        inner = innermost(result.evidence)
        same = result.outcome == "candidate_error" and inner.get("detail") == CLOSED
        record = {
            "provider": provider,
            "sample_id": sample,
            **plan["scopes"][provider]["cases"][sample],
            "outcome": result.outcome,
            "reproduced_exit": same,
        }
        capture = current.capture
        if capture is not None and same and not capture["truncated"]:
            record.update(characterize(capture, tree))
        else:
            record["cause"] = "unclassified_changed_or_missing_exit"
        return record

    rows = []
    with (
        patch.object(Candidate, "_close_after_failure", observe),
        ThreadPoolExecutor(max_workers=3) as pool,
        (out / "receipts.jsonl").open("xb") as file,
    ):
        for row in pool.map(replay, sorted(jobs.items())):
            file.write(canonical(row) + b"\n")
            file.flush()
            rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "run"))
    for name in ("cache", "stage", "archives", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--plan-sha256")
    args = parser.parse_args()
    with ExitStack() as resources:
        docker = bind_campaign_runtime("docker", resources) if args.mode == "run" else "docker"
        if docker is None:
            raise RuntimeError("Isolated Docker runtime is unavailable")
        plan, jobs = case_records(args.stage, args.archives, args.cache, docker, resources)
        raw = canonical(plan)
        digest = sha256(raw).hexdigest()
        location = args.output / "plan.json"
        if args.mode == "plan":
            with location.open("xb") as stream:
                stream.write(raw)
            print(digest, flush=True)
            return
        if digest != args.plan_sha256 or raw != location.read_bytes():
            raise ValueError("Startup diagnostic differs from its frozen plan")
        rows = run_diagnostic(jobs, plan, args.output)
        counts = {}
        for provider in plan["scopes"]:
            group = [row for row in rows if row["provider"] == provider]
            counts[provider] = {
                "replays": len(group),
                "same_exit": sum(r["reproduced_exit"] for r in group),
                "causes": Counter(r["cause"] for r in group),
                "direct_import_failures": sum(r.get("direct", False) for r in group),
            }
        report = {
            "plan_sha256": digest,
            "receipts_sha256": sha256((args.output / "receipts.jsonl").read_bytes()).hexdigest(),
            "counts": counts,
            "provider_requests": 0,
            "publication_eligible": False,
        }
        with (args.output / "summary.json").open("xb") as stream:
            stream.write(canonical(report))
        print(canonical(report).decode(), flush=True)


if __name__ == "__main__":
    main()
