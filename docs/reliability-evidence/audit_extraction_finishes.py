"""Verify extraction rejections against saved replies, finishes and verdicts."""

import argparse
import ast
import json
from collections import Counter, defaultdict
from pathlib import Path

from audit_published_replication import (
    ALTERNATE,
    HAIKU,
    IMAGE,
    OFFLINE_IDS,
    PRIMARY,
    PROMPT_SHA256,
    WORKER_SHA256,
    Evidence,
    dataset,
    digest,
    fresh_score,
    haiku_parser_replay,
    public_task,
    require,
    task_id,
    verdict,
)

from graybench.datasets import load_suite
from graybench.extraction import FENCE_V3, _fence_blocks, extract
from graybench.identity import identity

POLICY = "unique_entrypoint_fence_v5"


def finish_and_empty_channel(model, response):
    if model == "gemini":
        (candidate,) = response["candidates"]
        return candidate["finishReason"], None
    if model == "haiku":
        return response["stop_reason"], None
    message = response["message"]
    thinking_only = not message["content"].strip() and bool(message.get("thinking", "").strip())
    return response["done_reason"], "thinking_only" if thinking_only else None


def entrypoint_blocks(text, entry_point):
    definitions = []
    for block in _fence_blocks(text, FENCE_V3, indented=True):
        try:
            tree = ast.parse(block.code)
        except SyntaxError:
            continue
        for node in tree.body:
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == entry_point
            ):
                definitions.append(ast.dump(node, include_attributes=False))
    return definitions


def audit_suite(evidence, model, suite, tasks, repeats, verified_passes, policy):
    directory = "fresh/haiku/batch" if model == "haiku" else f"fresh/{model}"
    alternate = f"extraction-sensitivity/{model}/{suite}"
    stages_by_finish = defaultdict(Counter)
    rejection_reasons_by_finish = defaultdict(Counter)
    competing_definitions = Counter()
    empty_answer_channels = Counter()
    compared = Counter()
    passes = 0
    for number in sorted(OFFLINE_IDS):
        task, test = tasks[task_id(number)]
        for sample in range(repeats):
            stem = f"{suite}-{number:03d}" if model == "haiku" else f"{suite}-{number:03d}-{sample}"
            answer = evidence.json(f"{directory}/answers/{stem}.json")
            finish, empty_channel = finish_and_empty_channel(model, answer["response"])
            text = answer["text"]
            original = extract(text, task, PRIMARY)
            prior = extract(text, task, ALTERNATE)
            current = extract(text, task, policy)
            saved = verdict(
                evidence,
                f"{directory}/verdicts/{stem}.json",
                task,
                suite,
                test,
                text,
                PRIMARY,
                sample=None if model == "haiku" else sample,
            )
            if (original.error is None) != (prior.error is None) or (
                original.error is None
                and prior.error is None
                and (original.code, original.public_prefix) != (prior.code, prior.public_prefix)
            ):
                alternate_row = verdict(
                    evidence,
                    f"{alternate}/{stem}.json",
                    task,
                    suite,
                    test,
                    text,
                    ALTERNATE,
                    sample=sample,
                )
                require(
                    alternate_row["prior_status"] == saved["status"]
                    and alternate_row["prior_method"] == original.method,
                    f"Alternate points to a different original verdict: {model}/{stem}",
                )
                saved = alternate_row
            require(
                bool(prior.error) == bool(current.error) == (saved["phase"] == "extraction"),
                f"Extraction outcome differs: {model}/{stem}",
            )
            stages_by_finish[finish][f"{saved['phase']}/{saved['status']}"] += 1
            passes += saved["status"] == "pass"
            if current.error is None:
                require(
                    (current.code, current.public_prefix) == (prior.code, prior.public_prefix),
                    f"Selected source differs: {model}/{stem}",
                )
                compared["same_program"] += 1
                continue
            compared["both_rejected"] += 1
            rejection_reasons_by_finish[finish][current.error] += 1
            if empty_channel:
                empty_answer_channels[empty_channel] += 1
            blocks = entrypoint_blocks(text, task.entry_point)
            if len(blocks) > 1:
                equivalent = len(set(blocks)) == 1
                competing_definitions[
                    "same_function_ast" if equivalent else "different_function_ast"
                ] += 1
    require(passes == verified_passes, f"Pass count differs from replay summary: {model}/{suite}")
    return {
        "responses": len(OFFLINE_IDS) * repeats,
        "saved_passes": passes,
        "extraction_comparison": compared,
        "verdict_stages_by_finish": stages_by_finish,
        "extraction_reasons_by_finish": rejection_reasons_by_finish,
        "rejected_answers_with_multiple_entrypoint_definitions": competing_definitions,
        "rejected_empty_answer_channels": empty_answer_channels,
    }


def audit(archive, policy=POLICY):
    evidence = Evidence(archive)
    template = evidence.read("source/published-prompt-template.txt").decode("utf-8")
    template = template.replace("\r\n", "\n")
    require(digest(template) == PROMPT_SHA256, "Published prompt template differs")
    results = {}
    for suite in ("normal", "hard"):
        released = dataset(evidence, suite)
        tasks = {key: (public_task(suite, row), row["test"]) for key, row in released.items()}
        for model, repeats in (("gemini", 5), ("gpt-oss", 1)):
            fresh_score(evidence, suite, released, model, template)
            summary = evidence.json(f"extraction-sensitivity/{model}/{suite}/summary.json")
            results[f"{model}/{suite}"] = audit_suite(
                evidence,
                model,
                suite,
                tasks,
                repeats,
                summary["v4"]["pass"],
                policy,
            )
    haiku = haiku_parser_replay(evidence)
    tasks = {
        row.public.task_id: (row.public, row.upstream_test)
        for row in load_suite("normal", archive / "haiku-dataset")
    }
    results["haiku/normal"] = audit_suite(
        evidence, "haiku", "normal", tasks, 1, haiku["v4"]["passes"], policy
    )
    return {
        "schema": "graybench_qhe_extraction_finish_audit_v1",
        "extraction_policies": [ALTERNATE, policy],
        "haiku_model": HAIKU,
        "evaluator_image": IMAGE,
        "native_worker_sha256": WORKER_SHA256,
        "provider_requests": 0,
        "candidate_executions": 0,
        "publication_eligible": False,
        "runs": results,
        "input_file_count": len(evidence.hashes),
        "input_receipts_digest": identity(evidence.hashes),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument(
        "--policy",
        choices=(POLICY, "unique_entrypoint_fence_v6", "unique_entrypoint_fence_v7"),
        default=POLICY,
    )
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    raw = (json.dumps(audit(args.archive, args.policy), sort_keys=True, indent=2) + "\n").encode()
    if args.check:
        # Git can check out the tracked JSON receipt with Windows line endings.
        saved = args.receipt.read_bytes().replace(b"\r\n", b"\n")
        require(saved == raw, "Extraction finish audit differs")
    else:
        with args.receipt.open("xb") as output:
            output.write(raw)
    print(f"Verified saved-response extraction audit {digest(raw.decode())}")


if __name__ == "__main__":
    main()
