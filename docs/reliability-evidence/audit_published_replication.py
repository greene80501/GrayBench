"""Recalculate Qiskit HumanEval replication diagnostics from retained receipts."""

import argparse
import ast
import json
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from graybench.contracts import PublicTask
from graybench.datasets import load_suite
from graybench.extraction import FENCE_V3, _fence_blocks, extract
from graybench.identity import identity
from graybench.qhe_population import EXTERNAL_IDS, PINS

RELEASE = "1c4a349094524b15e99171fa57c10a05d09e3f71"
SOURCE_MANIFEST_SHA256 = "2cf5133a9d82378855cd0a82b6c88809e9a0ca8f2bb02108daa50c15e2d9dee1"
PROMPT_FILE_SHA256 = "9704e3134e5fa7cb70cf6e8d4632ab9d0b40b23ae134f85167477fa38a4d13f2"
PROMPT_SHA256 = "b37858c055767d3df3e21aa4b82fbe235023e21082e58aaa70070328b95c07a6"
IMAGE = "sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac"
WORKER_SHA256 = "9f715c58752c9f8631a19a429b43ba344fa3e042d1a008240bfc86e371ac599e"
SUITES = ("normal", "hard")
ALL_IDS = set(range(151))
OFFLINE_IDS = ALL_IDS - set(EXTERNAL_IDS)
OUTCOMES = {"pass", "fail", "candidate_error", "timeout"}
PRIMARY = "raw_or_single_python_fence_v1"
ALTERNATE = "unique_entrypoint_fence_v4"
ARCHIVES = {
    "gemini": ("Gemini 3.6 Flash", "gemini-3.6-flash"),
    "gemma": ("Gemma-3-4B-IT", "gemma-3-4b-it"),
}
HAIKU = "claude-haiku-4-5-20251001"


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


class Evidence:
    def __init__(self, root):
        self.root = root
        self.hashes = {}

    def read(self, name):
        raw = (self.root / name).read_bytes()
        digest = sha256(raw).hexdigest()
        require(self.hashes.setdefault(name, digest) == digest, f"Evidence changed: {name}")
        return raw

    def json(self, name):
        return json.loads(self.read(name))


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def task_id(number):
    return f"qiskitHumanEval/{number}"


def public_task(suite, task):
    return PublicTask(
        suite=suite,
        task_id=task["task_id"],
        family_id=task["task_id"],
        entry_point=task["entry_point"],
        prompt=task["prompt"],
        prompt_format="function_completion" if suite == "normal" else "standalone_function",
    )


def dataset(evidence, suite):
    rows = evidence.json(f"source/{suite}-tasks.json")
    tasks = {r["task_id"]: r for r in rows}
    require(len(rows) == len(tasks) and set(tasks) == {task_id(i) for i in ALL_IDS},
            f"Incomplete released {suite} task roster")
    return tasks


def verdict(evidence, stem, task, suite, test, text, policy, *, sample=None):
    row = evidence.json(stem)
    require(
        row["task_id"] == task.task_id
        and row.get("suite", suite) == suite
        and row.get("sample") == sample
        and row["status"] in OUTCOMES
        and row["completion_sha256"] == digest(text),
        f"Answer or verdict identity differs: {stem}",
    )
    if policy is None:
        code, prefix, method, error = text, "", "released_candidate", None
    else:
        extracted = extract(text, task, policy=policy)
        code, prefix, method, error = (
            extracted.code, extracted.public_prefix, extracted.method, extracted.error,
        )
    require(row["method"] == method, f"Extraction method differs: {stem}")
    if error is not None or not code.strip():
        phase = "extraction" if error is not None else "empty"
        require(row["status"] == "candidate_error" and row["phase"] == phase,
                f"Non-runnable answer has an execution verdict: {stem}")
        return row
    payload = {
        "protocol": "qhe-native-worker-v1",
        "suite": suite,
        "code": code,
        "public_prefix": prefix,
        "entry_point": task.entry_point,
        "test": test,
        "exception_policy": "test_exception_is_failure_v1",
    }
    require(
        row["code_sha256"] == digest(code)
        and row["test_sha256"] == digest(test)
        and row["payload_sha256"] == identity(payload),
        f"Worker payload differs: {stem}",
    )
    return row


def score(passes, answers):
    return {"passes": passes, "answers": answers, "percent": round(100 * passes / answers, 4)}


def contrast(paper, replay):
    names = {
        (True, True): "both_pass",
        (True, False): "published_only",
        (False, True): "graybench_only",
        (False, False): "both_nonpassing",
    }
    counts = Counter(zip(paper, replay, strict=True))
    return {label: counts[pair] for pair, label in names.items()}


def matched_replay(evidence, suite, tasks, archive):
    display, slug = ARCHIVES[archive]
    condition = evidence.json(f"archived/{archive}/condition.json")
    require(
        condition["image"] == IMAGE
        and condition["worker_sha256"] == WORKER_SHA256
        and condition["study_revision"] == RELEASE
        and condition["offline_ids"] == sorted(OFFLINE_IDS)
        and condition["exact_archived_candidate_and_tests"],
        f"Unexpected replay condition for {archive}",
    )
    flags = evidence.json(f"source/{slug}-{suite}-flags.json")["raw_task_results"]
    saved = evidence.json(f"source/{suite}-answers.json")["models"][display]
    require(set(flags) == set(saved) == set(tasks), f"Released roster differs for {archive}/{suite}")
    published_full, published_offline, local = [], [], []
    newly_passing = {}
    nonpassing_stages = Counter()
    for i in sorted(ALL_IDS):
        key = task_id(i)
        require(len(flags[key]) == len(saved[key]) == 5, f"Source sample count differs: {key}")
        task = public_task(suite, tasks[key])
        for sample, (label, answer) in enumerate(zip(flags[key], saved[key], strict=True)):
            published = label["passed"]
            require(type(published) is bool and answer["passed"] is published,
                    f"Source label differs: {archive}/{suite}/{key}/{sample}")
            published_full.append(published)
            if i not in OFFLINE_IDS:
                continue
            row = verdict(
                evidence, f"archived/{archive}/verdicts/{suite}-{i:03d}-{sample}.json",
                task, suite, tasks[key]["test"], answer["code"], None, sample=sample,
            )
            require(row["historical_pass"] is published, f"Replay label differs at {key}")
            passed = row["status"] == "pass"
            published_offline.append(published)
            local.append(passed)
            if passed and not published:
                newly_passing[key, sample] = (row, answer)
            if published and not passed:
                nonpassing_stages[row["phase"]] += 1
    return {
        "published_full": score(sum(published_full), len(published_full)),
        "published_shared_ids": score(sum(published_offline), len(published_offline)),
        "graybench_replay": score(sum(local), len(local)),
        "paired_verdicts": contrast(published_offline, local),
        "published_only_by_replay_phase": dict(nonpassing_stages),
    }, newly_passing



def fresh_score(evidence, suite, tasks, model, template):
    condition = evidence.json(f"fresh/{model}/condition.json")
    is_gemini = model == "gemini"
    model_id = "gemini-3.6-flash" if is_gemini else "gpt-oss:20b"
    samples = 5 if is_gemini else 1
    require(
        condition["model"] == model_id
        and condition["samples_per_task"] == samples
        and condition["image"] == IMAGE
        and condition["worker_sha256"] == WORKER_SHA256
        and condition["offline_task_ids"] == sorted(OFFLINE_IDS)
        and condition["prompt_template_sha256"] == PROMPT_SHA256
        and condition["source_manifest_sha256"] == SOURCE_MANIFEST_SHA256,
        f"Unexpected fresh condition for {model}",
    )
    counts, finish_by_outcome = Counter(), {}
    for i in sorted(OFFLINE_IDS):
        released = tasks[task_id(i)]
        task = public_task(suite, released)
        prompt = template.replace("{problem_description}", task.prompt)
        for sample in range(samples):
            stem = f"{suite}-{i:03d}-{sample}.json"
            generation = evidence.json(f"fresh/{model}/answers/{stem}")
            response = generation["response"]
            if is_gemini:
                request = {
                    "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.8, "maxOutputTokens": 8192,
                                         "candidateCount": 1},
                }
                candidate, = response["candidates"]
                parts = candidate.get("content", {}).get("parts", [])
                text = "".join(p["text"] for p in parts
                               if isinstance(p.get("text"), str) and not p.get("thought"))
                version, finish = response["modelVersion"], candidate["finishReason"]
            else:
                request = {
                    "model": model_id, "messages": [{"role": "user", "content": prompt}],
                    "stream": False, "think": "medium",
                    "options": {"temperature": 0.0, "top_k": 1, "num_predict": 8192,
                                "num_ctx": 12288},
                }
                text = response["message"]["content"]
                version, finish = response["model"], response["done_reason"]
            require(
                generation["request"] == request
                and generation["request_sha256"] == identity(request)
                and generation["text"] == text
                and generation["response_model"] == version == model_id
                and generation["task_id"] == task.task_id
                and generation["sample"] == sample,
                f"Captured generation differs: {model}/{stem}",
            )
            row = verdict(
                evidence, f"fresh/{model}/verdicts/{stem}", task, suite, released["test"],
                text, PRIMARY, sample=sample,
            )
            require(row["response_model"] == version
                    and row["request_sha256"] == generation["request_sha256"],
                    f"Verdict refers to a different generation: {model}/{stem}")
            counts[row["status"]] += 1
            finish_by_outcome.setdefault(finish, Counter())[row["status"]] += 1
    return {
        "model": model_id,
        "score": score(counts["pass"], sum(counts.values())),
        "outcomes": dict(counts),
        "finish_by_outcome": {finish: dict(c) for finish, c in finish_by_outcome.items()},
        "output_limit": 8192,
    }


def gap_terms(comparison, fresh):
    ordered = [comparison[key] for key in ("published_full", "published_shared_ids", "graybench_replay")]
    values = [100 * Fraction(row["passes"], row["answers"]) for row in (*ordered, fresh["score"])]
    terms = ("task_scope", "saved_answer_judging", "fresh_vs_saved_answers")
    result = dict(zip(terms, (round(float(b - a), 4) for a, b in zip(values, values[1:])),
                      strict=True))
    result["full_difference"] = round(float(values[-1] - values[0]), 4)
    return result


def runtime_intervention(evidence, newly_passing, receipt_name="gemini-hard-ibm-runtime-replay.json"):
    from audit_quantum_leap_hard_logs import log_cause

    causes = Counter(log_cause(answer.get("logs"), False)
                     for _, answer in newly_passing.values())
    target = {key for key, (_, answer) in newly_passing.items()
              if log_cause(answer.get("logs"), False) == "ibm_runtime_missing"}
    run = evidence.json(receipt_name)
    observed = set()
    outcomes = Counter()
    for case in run["cases"]:
        key = case["task_id"], case["sample"]
        require(key in target and key not in observed, f"Unexpected dependency replay at {key}")
        original, _ = newly_passing[key]
        changed = case["without_runtime"]
        require(
            case["pinned_image"] == IMAGE
            and case["without_runtime_image"] != IMAGE
            and case["with_runtime"] == original["status"] == "pass"
            and changed["status"] in {"fail", "candidate_error"}
            and changed["exception_type"] == "ModuleNotFoundError"
            and "qiskit_ibm_runtime" in changed["detail"]
            and all(changed[field] == original[field]
                    for field in ("completion_sha256", "test_sha256", "payload_sha256")),
            f"Dependency intervention differs at {key}",
        )
        observed.add(key)
        outcomes[changed["status"]] += 1
    require(observed == target and observed, "Missing dependency intervention case")
    return {
        "published_log_causes": dict(causes),
        "paired_missing_runtime_failures": len(observed),
        "outcomes_without_runtime": dict(outcomes),
    }



def haiku_parser_replay(evidence):
    pin = PINS["normal"]
    parquet = f"haiku-dataset/normal/{pin['revision'][:12]}/data/test-00000-of-00001.parquet"
    evidence.read(parquet)
    require(evidence.hashes[parquet] == pin["sha256"], "Haiku dataset differs")
    pinned = {
        task.public.task_id: task for task in load_suite("normal", evidence.root / "haiku-dataset")
    }
    condition = evidence.json("fresh/haiku/condition.json")
    selected = sorted(OFFLINE_IDS)
    require(condition["image"] == IMAGE and condition["model"] == HAIKU
            and condition["corpus"] == pin
            and condition["native_worker_sha256"] == WORKER_SHA256
            and condition["configured_tasks"] == len(selected), "Haiku condition differs")
    batch = evidence.json("fresh/haiku/batch-request.json")
    intent = evidence.json("fresh/haiku/batch-post-intent.json")
    require(intent["body_sha256"] == identity(batch) and intent["requests"] == len(selected),
            "Haiku batch request hash differs")
    requests = {r["custom_id"]: r["params"] for r in batch["requests"]}
    lines = [json.loads(line) for line in evidence.read("fresh/haiku/results.jsonl").splitlines()]
    responses = {line["custom_id"]: line["result"] for line in lines}
    expected = {f"normal-{i:03d}" for i in selected}
    require(
        len(lines) == len(batch["requests"]) == len(expected)
        and responses.keys() == requests.keys() == expected,
        "Haiku batch task IDs are incomplete, duplicated or unexpected",
    )
    outcomes_v1, outcomes_v4 = Counter(), Counter()
    blocks_by_rejection, phase_by_nonpass = Counter(), Counter()
    changed_count = gained = lost = 0
    for i in selected:
        stem = f"normal-{i:03d}"
        task = pinned[task_id(i)]
        request = {
            "model": HAIKU,
            "messages": [{"role": "user", "content": task.public.prompt}],
            "max_tokens": 4096,
        }
        raw = responses[stem]
        message = raw["message"]
        text = "".join(part["text"] for part in message["content"] if part["type"] == "text")
        saved = evidence.json(f"fresh/haiku/batch/answers/{stem}.json")
        request_digest = identity(request)
        require(
            raw["type"] == "succeeded" and message["model"] == HAIKU
            and saved["response"] == message and saved["request"] == requests[stem] == request
            and saved["text"] == text and saved["task_id"] == task.public.task_id
            and saved["request_sha256"] == request_digest,
            f"Haiku generation differs for {stem}",
        )
        old = verdict(evidence, f"fresh/haiku/batch/verdicts/{stem}.json",
                      task.public, "normal", task.upstream_test, text, PRIMARY)
        require(old["request_sha256"] == request_digest, f"Haiku verdict differs at {stem}")
        first = extract(text, task.public, policy=PRIMARY)
        second = extract(text, task.public, policy=ALTERNATE)
        changed = bool(first.error) != bool(second.error) or (
            not first.error and not second.error and
            (first.code, first.public_prefix) != (second.code, second.public_prefix)
        )
        new = old
        if changed:
            new = verdict(evidence, f"extraction-sensitivity/haiku/normal/{stem}.json",
                          task.public, "normal", task.upstream_test, text, ALTERNATE, sample=0)
            require(new["prior_status"] == old["status"] and new["prior_method"] == first.method,
                    f"Alternate verdict points to a different earlier verdict at {stem}")
        if second.error:
            phase_by_nonpass["extraction"] += 1
            matching = 0
            for fence in _fence_blocks(text, FENCE_V3, indented=True):
                try:
                    tree = ast.parse(fence.code)
                except SyntaxError:
                    continue
                matching += any(
                    isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and node.name == task.public.entry_point
                    for node in tree.body
                )
            blocks_by_rejection[str(matching)] += 1
        elif new["status"] != "pass":
            phase_by_nonpass[new["phase"]] += 1
        outcomes_v1[old["status"]] += 1
        outcomes_v4[new["status"]] += 1
        changed_count += changed
        gained += old["status"] != "pass" and new["status"] == "pass"
        lost += old["status"] == "pass" and new["status"] != "pass"
    published_passes = 75
    low = published_passes - len(EXTERNAL_IDS)
    return {
        "model": HAIKU,
        "published_zero_shot": score(published_passes, len(ALL_IDS)),
        "published_possible_passes_on_shared_ids": [low, published_passes],
        "remaining_published_pass_gap_on_shared_ids": [
            low - outcomes_v4["pass"], published_passes - outcomes_v4["pass"],
        ],
        "v1": score(outcomes_v1["pass"], len(selected)),
        "v4": score(outcomes_v4["pass"], len(selected)),
        "v4_outcomes": dict(outcomes_v4),
        "different_extractions": changed_count,
        "gained": gained,
        "lost": lost,
        "v4_nonpass_phase_counts": dict(phase_by_nonpass),
        "v4_extraction_rejections_by_matching_function_blocks": dict(blocks_by_rejection),
    }


def gemma_check_intervention(evidence, tasks):
    run = evidence.json("gemma-normal-check-invocation-replay.json")
    require(run["image"] == IMAGE and run["study_revision"] == RELEASE
            and run["worker_sha256"] == WORKER_SHA256
            and run["source_manifest_sha256"] == SOURCE_MANIFEST_SHA256,
            "Gemma intervention condition differs")
    saved = evidence.json("source/normal-answers.json")["models"][ARCHIVES["gemma"][0]]
    cases = set()
    outcomes = Counter()
    for case in run["cases"]:
        key, sample, group = case["task_id"], case["sample"], case["group"]
        require((key, sample) not in cases and key in tasks, "Gemma intervention case differs")
        cases.add((key, sample))
        task = tasks[key]
        checked, loaded = case["with_check"], case["load_only"]
        if group == "canonical":
            require(sample is None, "Gemma canonical control cannot have a generation slot")
            code = task["prompt"] + task["canonical_solution"]
            require(checked["status"] == loaded["status"] == "pass",
                    "Gemma canonical outcome differs")
        else:
            answer = saved[key][sample]
            require(answer["passed"], "Gemma intervention expects a published pass")
            code = answer["code"]
            number = int(key.rsplit("/", 1)[-1])
            first = evidence.json(f"archived/gemma/verdicts/normal-{number:03d}-{sample}.json")
            require(first["status"] == case["previous_status"] == checked["status"]
                    and first.get("exception_type") == checked["exception_type"],
                    "Gemma intervention did not reproduce the saved baseline")
            require(loaded["status"] == "pass"
                    and ((group == "disagreement" and checked["status"] != "pass")
                         or (group == "agreeing_answer" and checked["status"] == "pass")),
                    "Unexpected Normal check intervention result")
        payload = {
            "protocol": "qhe-native-worker-v1",
            "suite": "normal",
            "code": code,
            "public_prefix": "",
            "entry_point": task["entry_point"],
            "test": task["test"],
            "exception_policy": "test_exception_is_failure_v1",
        }
        require(case["code_sha256"] == digest(code) and case["test_sha256"] == digest(task["test"])
                and checked["payload_sha256"] == identity(payload)
                and loaded["payload_sha256"] == identity({**payload, "suite": "hard"}),
                "Gemma intervention used different candidate or test bytes")
        outcomes[group] += 1
    return dict(outcomes)


def assembled_controls(evidence):
    data = evidence.json("released-controls-assembled-summary.json")
    control = evidence.json("released-task104-control.json")
    for suite in SUITES:
        canonical_controls = data[suite]["canonical"]
        require(sum(canonical_controls["counts"].values()) == len(OFFLINE_IDS)
                and canonical_controls["nonpassing_canonical_tasks"] == [task_id(104)]
                and control[suite]["canonical_original"]["status"] == "fail"
                and control[suite]["constant_original"]["status"] == "pass",
                f"Released test control outcomes differ: {suite}")
    return {
        "canonical_passes_per_suite": {suite: data[suite]["canonical"]["counts"]["pass"]
                                       for suite in SUITES},
        "canonical_failure": task_id(104),
        "incorrect_control_accepted_on_same_task": True,
    }


def audit(root):
    evidence = Evidence(root)
    manifest = evidence.json("source/manifest.json")
    require(manifest["revision"] == RELEASE
            and evidence.hashes["source/manifest.json"] == SOURCE_MANIFEST_SHA256,
            "Published release manifest differs")
    for item in manifest["files"]:
        name = f"source/{item['path']}"
        data = evidence.read(name)
        require(len(data) == item["bytes"] and evidence.hashes[name] == item["sha256"],
                f"Published release file differs: {name}")
    template = evidence.read("source/published-prompt-template.txt").decode("utf-8").replace("\r\n", "\n")
    require(evidence.hashes["source/published-prompt-template.txt"] == PROMPT_FILE_SHA256
            and digest(template) == PROMPT_SHA256,
            "Published prompt template differs")
    gemini, gemma, gpt_oss = {}, {}, {}
    for suite in SUITES:
        tasks = dataset(evidence, suite)
        comparison, newly_passing = matched_replay(evidence, suite, tasks, "gemini")
        fresh = fresh_score(evidence, suite, tasks, "gemini", template)
        gemini[suite] = {
            **comparison, "fresh": fresh, "gap_percentage_points": gap_terms(comparison, fresh),
        }
        if suite == "hard":
            gemini[suite]["dependency_audit"] = runtime_intervention(evidence, newly_passing)
        gemma[suite], _ = matched_replay(evidence, suite, tasks, "gemma")
        if suite == "normal":
            gemma[suite]["test_invocation_intervention"] = gemma_check_intervention(evidence, tasks)
        gpt_oss[suite] = fresh_score(evidence, suite, tasks, "gpt-oss", template)
    return {
        "schema": "graybench_qhe_published_replication_audit_v1",
        "study_revision": RELEASE,
        "evaluator_image": IMAGE,
        "native_worker_sha256": WORKER_SHA256,
        "excluded_external_task_ids": sorted(EXTERNAL_IDS),
        "gemini_3_6_flash": gemini,
        "gemma_3_4b_it_replay": gemma,
        "haiku_4_5_normal": haiku_parser_replay(evidence),
        "gpt_oss_20b_local": gpt_oss,
        "released_reference_controls": assembled_controls(evidence),
        "input_file_count": len(evidence.hashes),
        "input_receipts_digest": identity(evidence.hashes),
        "provider_requests": 0,
        "publication_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    summary = audit(args.input)
    raw = (json.dumps(summary, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()
    if args.check:
        require(args.receipt.read_bytes() == raw, "Saved replication audit differs")
    else:
        with args.receipt.open("xb") as output:
            output.write(raw)
    print(sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
