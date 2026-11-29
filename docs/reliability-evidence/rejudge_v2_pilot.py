"""Read and rejudge legacy V2 exports with the pinned Native development judge."""

import argparse
import hashlib
import json
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

from graybench.binary_comparison import load_binary_json
from graybench.bundle_signature import read_regular_file
from graybench.campaign_runner import bind_campaign_runtime, unavailable_runtime
from graybench.datasets import PINS, load_suite
from graybench.identity import canonical, identity
from graybench.judge import Judgment
from graybench.judgment_evidence import completion_binding, validate_judgment_result
from graybench.native_assembly import native_payload
from graybench.native_cohort import IMAGE_DIGEST, freeze_native_cohort, task_key
from graybench.native_judge import NativeJudge
from graybench.provenance import source_manifest
from graybench.qhe_population import offline_exclusions
from graybench.reference_scan import inspect_reference_scan, run_evidence_cases

FORMAT = "graybench-v2-native-rejudge-plan-v1"
PURPOSE = "legacy V2 verdict comparison; development only"
EXTRACTION = "unique_entrypoint_fence_v4"
DIFFICULTIES = frozenset({"basic", "intermediate", "advanced", "difficult"})
ARCHIVE_BYTES = 128 * 1024 * 1024


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def legacy_dataset_hash(tasks):
    """Reproduce the V2 Task.to_dict serialization on the pinned parquet schema."""
    records = []
    for task in tasks:
        difficulty = task.upstream_difficulty.strip().lower()
        records.append(
            {
                "task_id": task.public.task_id,
                "prompt": task.public.prompt,
                "entry_point": task.public.entry_point,
                "test": task.upstream_test,
                "canonical_solution": task.canonical_solution,
                "difficulty": difficulty if difficulty in DIFFICULTIES else "unknown",
                "suite": task.public.suite,
                "metadata": {},
            }
        )
    return sha256(json.dumps(records, sort_keys=True, ensure_ascii=False).encode("utf-8"))


def read_jsonl(path, *, allow_empty=False):
    raw = (
        b""
        if allow_empty and path.is_file() and path.stat().st_size == 0
        else read_regular_file(path, limit=ARCHIVE_BYTES, label="V2 export")
    )
    records = [load_binary_json(line) for line in raw.split(b"\n") if line.strip()]
    if any(type(record) is not dict for record in records):
        raise ValueError("V2 export rows must be JSON objects")
    return sha256(raw), records


def captured_exchange(raw, provider):
    """Project captured SDK data by the original V2 adapters' answer rules."""
    raw = load_binary_json(raw.encode("utf-8")) if isinstance(raw, str) else raw
    request = raw.get("graybench_request") if isinstance(raw, dict) else None
    if not isinstance(request, dict):
        return None, None
    digest = identity(request)
    try:
        if provider == "google":
            system = request["config"].get("system_instruction")
            user = request["contents"]
            candidates = raw["candidates"] or []
            content = (candidates[0].get("content") or {}) if candidates else {}
            answer = "".join(
                part.get("text") or ""
                for part in (content.get("parts") or [])
                if not part.get("thought")
            )
        elif provider == "openai":
            messages = request["messages"]
            roles = [message["role"] for message in messages]
            if roles not in (["user"], ["system", "user"]):
                return None, digest
            system = messages[0]["content"] if len(messages) == 2 else None
            user = messages[-1]["content"]
            choices = raw["choices"]
            message = (choices[0].get("message") or {}) if choices else {}
            answer = message.get("content") or ""
        else:
            return None, digest
        return (request["model"], system, user, answer), digest
    except (TypeError, KeyError, AttributeError, IndexError):
        return None, digest


def archive_snapshot(cache, metadata_path, attempts_path, image):
    if not IMAGE_DIGEST.fullmatch(image):
        raise ValueError("Use the immutable destination image ID")
    metadata_digest, metadata = read_jsonl(metadata_path)
    if len(metadata) != 1:
        raise ValueError("V2 metadata must contain one run")
    record = metadata[0]
    run_id, suite, repeats = (record[key] for key in ("run_id", "suite", "n_samples"))
    if suite not in PINS or type(repeats) is not int or not 1 <= repeats <= 100:
        raise ValueError("Unsupported V2 run suite or sample count")
    pinned = load_suite(suite, cache)
    source_tasks = {task.public.task_id: task for task in pinned}
    environment = load_binary_json(record["environment_info"].encode("utf-8"))
    manifest = environment.get("manifest", {})
    task_ids = manifest.get("task_ids")
    dataset_matches = record.get("dataset_version") == PINS[suite]["revision"] and record.get(
        "dataset_hash"
    ) == legacy_dataset_hash(pinned)
    has_schedule = (
        manifest.get("protocol") == "graybench-v2"
        and type(task_ids) is list
        and task_ids
        and all(type(key) is str for key in task_ids)
        and len(task_ids) == len(set(task_ids))
    )
    attempts_digest, attempts = read_jsonl(attempts_path, allow_empty=True)
    observed = {}
    for attempt in attempts:
        task_id, replicate = attempt["task_id"], attempt["sample_id"]
        if (
            attempt["run_id"] != run_id
            or type(task_id) is not str
            or type(replicate) is not int
            or not 0 <= replicate < repeats
            or (task_id, replicate) in observed
        ):
            raise ValueError("V2 attempts have foreign or duplicate sample identities")
        observed[task_id, replicate] = attempt
    scheduled = (
        [(key, repeat) for key in task_ids for repeat in range(repeats)] if has_schedule else None
    )
    if scheduled is not None and observed.keys() - set(scheduled):
        raise ValueError("V2 attempts include a sample outside the declared schedule")
    if dataset_matches and has_schedule and set(task_ids) - source_tasks.keys():
        raise ValueError("V2 schedule differs from the pinned task identities")

    exclusions = offline_exclusions(suite)
    selected = (
        set(task_ids)
        if (dataset_matches and has_schedule and manifest.get("track") == "single_generation")
        else set()
    )
    tasks = {
        task_key(task): task
        for task in pinned
        if (task.public.task_id in selected and task_key(task) not in exclusions)
    }
    cohort = None
    judges = {}
    if tasks:
        omitted = {
            task_key(task): exclusions.get(task_key(task), "outside_archived_schedule")
            for task in pinned
            if task_key(task) not in tasks
        }
        cohort = freeze_native_cohort(
            tuple(tasks.values()),
            cache=cache,
            suite=suite,
            population="custom_development",
            image=image,
            extraction=EXTRACTION,
            label="archived V2 prompt replay",
            excluded=omitted,
        )
        judge = NativeJudge(cohort, tuple(tasks.values()), cache=cache)
        judges = {key: identity(judge.configuration(task)[1]) for key, task in tasks.items()}

    slots, eligible_answers = {}, {}
    for task_id, replicate in scheduled if scheduled is not None else list(observed):
        key = f"{suite}/{task_id}"
        sample = f"{key}/{replicate}"
        attempt = observed.get((task_id, replicate))
        outcome = attempt.get("outcome") if attempt is not None else None
        completion = attempt.get("completion") if attempt is not None else None
        row = {"task_key": key, "replicate": replicate, "v2_outcome": outcome}
        if attempt is not None:
            row["attempt_digest"] = identity(attempt)
            row["v2_extraction_success"] = attempt.get("extraction_success")
        if outcome == "api_error":
            status = "api_error"
        elif not isinstance(completion, str):
            status = "no_returned_answer"
        else:
            row.update(completion_binding(completion))
            exchange, request_digest = captured_exchange(
                attempt.get("raw_response"), record["provider"]
            )
            row["captured_request_digest"] = request_digest
            if key not in tasks:
                status = "outside_verified_offline_scope"
            elif exchange is None:
                status = "capture_unverified"
            elif exchange[:2] != (record["model"], manifest.get("system_prompt")):
                status = "request_metadata_mismatch"
            elif attempt.get("prompt") != tasks[key].public.prompt or exchange[2] != attempt.get(
                "prompt"
            ):
                status = "prompt_mismatch"
            elif exchange[3] != completion:
                status = "completion_mismatch"
            else:
                status = "rejudge_ready"
                payload = native_payload(tasks[key], completion, EXTRACTION)
                row["destination_extraction"] = {
                    "method": payload["extraction_method"],
                    "accepted": "extraction_error" not in payload,
                    "code_sha256": payload.get("code_sha256"),
                }
                row["destination_judge_digest"] = judges[key]
                eligible_answers[sample] = completion
        row["status"] = status
        slots[sample] = row
    plan = {
        "format": FORMAT,
        "engine_source_digest": source_manifest()["digest"],
        "archive_reader_sha256": sha256(Path(__file__).read_bytes()),
        "source_run": run_id,
        "source_provider": record["provider"],
        "source_model": record["model"],
        "source_suite": suite,
        "source_status": record["status"],
        "source_prompt_policy": manifest.get("prompt_policy"),
        "source_dataset_revision": record.get("dataset_version"),
        "source_dataset_hash": record.get("dataset_hash"),
        "dataset_matches_pin": dataset_matches,
        "declared_schedule_available": bool(has_schedule),
        "declared_sample_count": len(scheduled) if scheduled is not None else None,
        "source_metadata_sha256": metadata_digest,
        "source_attempts_sha256": attempts_digest,
        "destination_image": image,
        "destination_cohort": cohort.model_dump(mode="json") if cohort is not None else None,
        "sample_order": list(slots),
        "slots": slots,
        "publication_eligible": False,
    }
    return plan, cohort, tasks, eligible_answers


def validate_result(plan, answers, sample, outcome, judge_digest, evidence):
    expect = plan["slots"][sample]
    completion = answers[sample]
    extracted = expect["destination_extraction"]
    judgment = evidence.get("judgment")
    if (
        expect["destination_judge_digest"] != judge_digest
        or {key: value for key, value in evidence.items() if key != "judgment"}
        != completion_binding(completion)
        or not isinstance(judgment, dict)
        or judgment.get("extraction_method") != extracted["method"]
        or judgment.get("code_sha256") != extracted["code_sha256"]
        or (not extracted["accepted"] and outcome != "candidate_error")
    ):
        raise ValueError("Rejudgment differs from the frozen task judge, answer, or extraction")
    validate_judgment_result(
        outcome, judgment, judge_digest, completion=completion, require_completion=True
    )


def evidence_report(plan, answers, evidence_path):
    if not answers:
        raise ValueError("The V2 replay has no eligible answers to verify")
    slots = plan["slots"]
    expected = {key: identity(slots[key]) for key in answers}
    ordered = iter(expected)

    def check(event):
        if event["kind"] == "header" and (
            event["purpose"] != PURPOSE
            or event["selection"] != {"plan_digest": identity(plan)}
            or event["source"] != source_manifest()
            or event["tasks"] != expected
        ):
            raise ValueError("V2 evaluation evidence differs from its frozen plan")
        if event["kind"] == "started" and event["task_key"] != next(ordered, None):
            raise ValueError("V2 evaluation evidence changed the frozen order")
        if event["kind"] == "result":
            validate_result(
                plan,
                answers,
                event["task_key"],
                event["outcome"],
                event["judge_digest"],
                event["evidence"],
            )

    scan = inspect_reference_scan(evidence_path, check_event=check)
    transitions = {
        key: {"v2_outcome": slots[key]["v2_outcome"], "native_outcome": outcome}
        for key, outcome in scan["results"].items()
    }
    return {
        "plan_digest": identity(plan),
        "declared_sample_count": plan["declared_sample_count"],
        "expected_judgments": len(answers),
        "judgment_states": Counter(row["status"] for row in slots.values()),
        "evidence_complete": scan["complete"],
        "pending_sample": scan["pending_task"],
        "per_sample_verdict_transitions": transitions,
        "evidence_sha256": scan["file_sha256"],
        "publication_eligible": False,
    }


def run_plan(plan, cohort, tasks, answers, cache, output, docker):
    if not answers:
        return {"state": "stopped", "reason": "no_verified_archived_answers"}
    with ExitStack() as resources:
        try:
            runtime = bind_campaign_runtime(docker, resources)
        except OSError:
            return {"state": "stopped", "reason": "local_docker_context_required"}
        if stopped := unavailable_runtime(SimpleNamespace(cohort=cohort), runtime):
            return stopped
        judge = NativeJudge(cohort, tuple(tasks.values()), cache=cache, docker=runtime)
        slots = plan["slots"]

        def assess(sample):
            completion = answers[sample]
            result = judge.evaluate(tasks[slots[sample]["task_key"]], completion)
            evidence = {**completion_binding(completion), "judgment": result.evidence}
            validate_result(plan, answers, sample, result.outcome, result.judge_digest, evidence)
            return Judgment(result.outcome, result.judge_digest, evidence)

        run_evidence_cases(
            [(sample, identity(slots[sample]), sample) for sample in answers],
            assess,
            output,
            purpose=PURPOSE,
            selection={"plan_digest": identity(plan)},
            expected_source_digest=plan["engine_source_digest"],
        )
    return evidence_report(plan, answers, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "run", "verify"))
    for arg in ("cache", "metadata", "attempts", "plan"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--image")
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--docker", default="docker")
    args = parser.parse_args()
    if args.command == "plan":
        if not args.image:
            parser.error("planning requires --image")
        frozen = None
        image = args.image
    else:
        if args.evidence is None:
            parser.error("run and verify require --evidence")
        frozen = args.plan.read_bytes()
        image = load_binary_json(frozen)["destination_image"]
    plan, cohort, tasks, answers = archive_snapshot(args.cache, args.metadata, args.attempts, image)
    if frozen is None:
        with args.plan.open("xb") as stream:
            stream.write(canonical(plan))
        result = {
            "plan_digest": identity(plan),
            "declared_sample_count": plan["declared_sample_count"],
            "status_counts": Counter(slot["status"] for slot in plan["slots"].values()),
            "publication_eligible": False,
        }
    elif frozen != canonical(plan):
        raise ValueError("V2 archive or destination differs from the frozen plan")
    elif args.command == "run":
        result = run_plan(plan, cohort, tasks, answers, args.cache, args.evidence, args.docker)
    else:
        result = evidence_report(plan, answers, args.evidence)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
