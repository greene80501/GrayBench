"""Paired replay of paper and upstream QiskitHumanEval Standard test bytes."""

import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from hashlib import sha256
from pathlib import Path

from graybench.batch_journal import BatchJournal
from graybench.campaign_runner import bind_campaign_runtime, unavailable_runtime
from graybench.campaign_setup import validate_host
from graybench.cli import _load_analysis_setup
from graybench.identity import canonical, identity
from graybench.ledger import Ledger
from graybench.native_assembly import check_test_shape, native_payload
from graybench.native_judge import MAX_PAYLOAD_BYTES
from graybench.provenance import source_manifest

MODEL = "Claude Opus 4.6"
SOURCE = "1c4a349094524b15e99171fa57c10a05d09e3f71"
FILE_SHA = {
    "published-run.json": "ad22793e8b633e951b87ceb23a7d2eba9fbd1a5f39d4a690cd6608b0638200c7",
    "published-problem-content.json": "60596ce99fdb142a49e5c90ab09881854d08f99aaf1ddf1a3fb0c5625685f483",
    "published-dataset.json": "9a2f06eb559311eec0628c1d10df7d703f4e11886df05d4c622390efe569ecdf",
    "comparison-judgments.jsonl": "ae1c6e55ac8ab425e7a14c42951e1b91aa48264c70d89c23e7ee8c268f1f8659",
}
BUNDLE_SHA = "2a348acfc00fcef88539645d639ec19af25f59ffff791073a1049e472ee78d22"
RESOLVED = {"pass", "fail", "candidate_error", "timeout"}
ARMS = ("pinned_test", "published_test")


def digest(data):
    return sha256(data).hexdigest()


def hex_file(path):
    return digest(path.read_bytes())


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    with path.open("xb") as stream:
        stream.write(canonical(value))


def take_inputs(directory, bundle, cache):
    for filename, expected in FILE_SHA.items():
        if hex_file(directory / filename) != expected:
            raise ValueError("Released study input differs from its declared fingerprint")
    assert hex_file(bundle / "manifest.json") == BUNDLE_SHA
    expected_ledger = read(bundle / "manifest.json")["files"]["ledger.sqlite"]["sha256"]
    assert hex_file(bundle / "ledger.sqlite") == expected_ledger
    with closing(Ledger(bundle / "ledger.sqlite", readonly=True)) as ledger:
        assert ledger.verify()["integrity"] == "verified"
        ((run,),) = ledger.db.execute("SELECT run_id FROM batch_registrations").fetchall()
        registration = BatchJournal(ledger)._registration(run)
    validate_host(registration.control_context)
    setup, tasks = _load_analysis_setup(canonical(registration.control_context["setup"]), cache)
    assert setup.cohort.suite == "normal" and setup.cohort.population == "offline_143"
    assert setup.protocol.generation_code_digest == source_manifest()["digest"]

    corpus = {row["task_id"]: row for row in read(directory / "published-dataset.json")}
    saved = read(directory / "published-problem-content.json")["models"][MODEL]
    recorded = read(directory / "published-run.json")["raw_task_results"]
    assert len(corpus) == len(saved) == len(recorded) == 151
    assert set(corpus) == set(saved) == set(recorded)
    assert sum(sample["passed"] for samples in recorded.values() for sample in samples) == 541
    before = {
        (r["task"], r["sample"]): r
        for line in (directory / "comparison-judgments.jsonl").read_bytes().splitlines()
        for r in (json.loads(line),)
    }
    assert len(before) == 715

    cases = []
    wires = {}
    for task in sorted(tasks, key=lambda t: int(t.public.task_id.rsplit("/", 1)[-1])):
        task_id = task.public.task_id
        peer = corpus[task_id]
        if peer["prompt"] != task.public.prompt or peer["entry_point"] != task.public.entry_point:
            continue
        check_test_shape(task.model_copy(update={"upstream_test": peer["test"]}))
        assert len(saved[task_id]) == len(recorded[task_id]) == 5
        for index, (sample, label) in enumerate(
            zip(saved[task_id], recorded[task_id], strict=True)
        ):
            key = f"normal/{task_id}"
            prior = before[key, index]
            assert type(label["passed"]) is bool and sample["passed"] is label["passed"]
            assert prior["paper_pass"] is label["passed"]
            code = sample["code"]
            payload = native_payload(task, code, setup.cohort.extraction)
            assert payload.get("extraction_error") is None
            assert digest(code.encode()) == prior["code_sha256"] == payload["completion_sha256"]
            payload["exception_policy"] = setup.cohort.exception_policy
            paired = (
                canonical(payload),
                canonical({**payload, "test": peer["test"]}),
            )
            assert all(len(wire) <= MAX_PAYLOAD_BYTES for wire in paired)
            record = {
                "task": key,
                "sample": index,
                "prompt_sha256": digest(task.public.prompt.encode()),
                "completion_sha256": payload["completion_sha256"],
                "candidate_code_sha256": payload["code_sha256"],
                "public_prefix_sha256": digest(payload["public_prefix"].encode()),
                "extraction": payload["extraction_method"],
                "pinned_test_sha256": digest(task.upstream_test.encode()),
                "published_test_sha256": digest(peer["test"].encode()),
                "tests_byte_identical": task.upstream_test == peer["test"],
                "paper_pass": label["passed"],
                "prior_pinned_outcome": prior["graybench_outcome"],
                "payload_sha256": dict(zip(ARMS, map(digest, paired), strict=True)),
            }
            cases.append(record)
            wires[key, index] = dict(zip(ARMS, paired, strict=True))
    assert len(cases) == 635
    assert sum(item["tests_byte_identical"] for item in cases) == 55
    plan = {
        "schema": "qhe-standard-alternate-test-replay-v1",
        "paper": "https://arxiv.org/html/2610.28678v1#S4.T2",
        "publication_eligible": False,
        "paper_artifact_commit": SOURCE,
        "replay_script_sha256": hex_file(Path(__file__)),
        "paper_model": MODEL,
        "inputs": FILE_SHA,
        "native_bundle_sha256": BUNDLE_SHA,
        "native_protocol_sha256": setup.protocol.digest,
        "engine_sha256": source_manifest()["digest"],
        "image": setup.cohort.image,
        "admission": "exact public prompt and entry point match; all five saved samples",
        "conditions": {
            "pinned_test": "the original upstream test bytes from the pinned GrayBench cohort",
            "published_test": "the exact test bytes from the authors' released Standard dataset",
        },
        "ordering": "alternate arm first by case index; evaluate both in consecutive fresh containers",
        "cases": cases,
    }
    return plan, wires, setup, tasks


def record_from(arm, case, wire, judge, native_judge_sha, plan_sha):
    condition = {
        "schema": "paired-test-byte-replay-v1",
        "native_judge_sha256": native_judge_sha,
        "plan_sha256": plan_sha,
        "task": case["task"],
        "sample": case["sample"],
        "arm": arm,
        "payload_sha256": digest(wire),
    }
    got = judge._execute(wire, identity(condition), {"diagnostic_condition": condition})
    return {
        **condition,
        "condition_sha256": got.judge_digest,
        "outcome": got.outcome,
        "evidence": got.evidence,
        "evidence_sha256": identity(got.evidence),
    }


def run(directory, bundle, cache, output, expected_plan):
    plan, wires, setup, tasks = take_inputs(directory, bundle, cache)
    plan_path = output / "plan.json"
    assert hex_file(plan_path) == expected_plan and plan_path.read_bytes() == canonical(plan)
    judge_tasks = {f"{t.public.suite}/{t.public.task_id}": t for t in tasks}
    with ExitStack() as resources:
        docker = bind_campaign_runtime("docker", resources)
        assert not unavailable_runtime(setup, docker)
        judge = setup.judge(cache, tasks, docker)
        judges = {key: identity(judge.configuration(t)[1]) for key, t in judge_tasks.items()}
        assert identity(judges) == setup.protocol.judge_digest

        def measure(index_case):
            index, case = index_case
            order = ARMS if index % 2 == 0 else ARMS[::-1]
            bound = wires[case["task"], case["sample"]]
            return [
                record_from(arm, case, bound[arm], judge, judges[case["task"]], expected_plan)
                for arm in order
            ]

        with (
            (output / "receipts.jsonl").open("xb") as stream,
            ThreadPoolExecutor(max_workers=4) as pool,
        ):
            for pair in pool.map(measure, enumerate(plan["cases"])):
                for result in pair:
                    stream.write(canonical(result) + b"\n")
                stream.flush()
    verify(directory, bundle, cache, output, expected_plan, save_summary=True)


def rates(cases, results):
    n = len(cases)
    totals = Counter()
    transitions = defaultdict(Counter)
    paper_merges = defaultdict(Counter)
    for case in cases:
        pair = results[case["task"], case["sample"]]
        expected = case["paper_pass"]
        present = {arm: pair[arm]["outcome"] for arm in ARMS}
        totals["paper_pass"] += expected
        for arm, outcome in present.items():
            totals[f"{arm}_pass"] += outcome == "pass"
            totals[f"{arm}_unresolved"] += outcome not in RESOLVED
            totals[f"{arm}_disagrees_with_paper"] += outcome in RESOLVED and (
                (outcome == "pass") != expected
            )
        key = "pass" if expected else "nonpass"
        for arm in ARMS:
            paper_merges[arm][f"{key}->{present[arm]}"] += 1
        totals["prior_pinned_binary_changed"] += (
            present["pinned_test"] in RESOLVED
            and case["prior_pinned_outcome"] in RESOLVED
            and ((present["pinned_test"] == "pass") != (case["prior_pinned_outcome"] == "pass"))
        )
        transitions[case["task"]][f"{present['pinned_test']}->{present['published_test']}"] += 1
        if all(x in RESOLVED for x in present.values()):
            before = present["pinned_test"] == "pass"
            after = present["published_test"] == "pass"
            totals["binary_changed_across_arms"] += before != after
            totals["changed_toward_paper"] += before != expected and after == expected
            totals["changed_away_from_paper"] += before == expected and after != expected
    return {
        "tasks": len({case["task"] for case in cases}),
        "answers": n,
        "totals": totals,
        "paper_to_replay_by_arm": paper_merges,
        "per_task_transitions": transitions,
    }


def verify(directory, bundle, cache, output, expected_plan, *, save_summary=False):
    plan, wires, setup, tasks = take_inputs(directory, bundle, cache)
    plan_path = output / "plan.json"
    assert hex_file(plan_path) == expected_plan and plan_path.read_bytes() == canonical(plan)
    rows = [json.loads(line) for line in (output / "receipts.jsonl").read_bytes().splitlines()]
    assert len(rows) == 2 * len(plan["cases"])
    judge_tasks = {f"{t.public.suite}/{t.public.task_id}": t for t in tasks}
    judge = setup.judge(cache, tasks)
    judges = {key: identity(judge.configuration(task)[1]) for key, task in judge_tasks.items()}
    assert identity(judges) == setup.protocol.judge_digest
    available = defaultdict(dict)
    for index, case in enumerate(plan["cases"]):
        scope = (case["task"], case["sample"])
        required = ARMS if index % 2 == 0 else ARMS[::-1]
        for row, arm in zip(rows[2 * index : 2 * index + 2], required, strict=True):
            expected = {
                "schema": "paired-test-byte-replay-v1",
                "native_judge_sha256": judges[scope[0]],
                "plan_sha256": expected_plan,
                "task": scope[0],
                "sample": scope[1],
                "arm": arm,
                "payload_sha256": digest(wires[scope][arm]),
            }
            assert all(row[key] == value for key, value in expected.items())
            assert row["condition_sha256"] == identity(expected)
            evidence = row["evidence"]
            assert evidence["diagnostic_condition"] == expected
            assert row["evidence_sha256"] == identity(evidence)
            if "worker_result" in evidence:
                worker = evidence["worker_result"]
                encoded = json.dumps(worker, sort_keys=True, separators=(",", ":")).encode()
                artifact = evidence["result_artifact"]
                assert artifact["sha256"] == digest(encoded) and artifact["size"] == len(encoded)
                assert worker["completed"] is True and row["outcome"] == worker["status"]
            elif row["outcome"] == "timeout":
                assert evidence["reason"] == "native_timeout"
            else:
                assert row["outcome"] in {"candidate_error", "infrastructure_error"}
                assert isinstance(evidence["reason"], str)
            assert arm not in available[scope]
            available[scope][arm] = row
    assert len(available) == len(plan["cases"])
    result = {
        "schema": plan["schema"],
        "paper_model": MODEL,
        "paper": plan["paper"],
        "plan_sha256": expected_plan,
        "receipts_sha256": hex_file(output / "receipts.jsonl"),
        "engine_sha256": plan["engine_sha256"],
        "image": plan["image"],
        "inputs": plan["inputs"],
        "provider_requests": 0,
        "publication_eligible": False,
        "all_exact_prompt_answers": rates(plan["cases"], available),
        "same_test_negative_control": rates(
            [c for c in plan["cases"] if c["tests_byte_identical"]], available
        ),
        "different_test_bytes": rates(
            [c for c in plan["cases"] if not c["tests_byte_identical"]], available
        ),
    }
    if save_summary:
        save(output / "summary.json", result)
    else:
        assert (output / "summary.json").read_bytes() == canonical(result)
    print(
        json.dumps(
            {
                key: {
                    "tasks": result[key]["tasks"],
                    "answers": result[key]["answers"],
                    "totals": result[key]["totals"],
                }
                for key in (
                    "all_exact_prompt_answers",
                    "same_test_negative_control",
                    "different_test_bytes",
                )
            },
            sort_keys=True,
        )
    )


def main():
    mode, source, ledger_bundle, dataset_cache, target, *values = sys.argv[1:]
    directory, bundle, cache, output = map(Path, (source, ledger_bundle, dataset_cache, target))
    if mode == "plan":
        assert not values
        plan, _, _, _ = take_inputs(directory, bundle, cache)
        save(output / "plan.json", plan)
        print(hex_file(output / "plan.json"), flush=True)
    elif mode == "run":
        (expected,) = values
        run(directory, bundle, cache, output, expected)
    elif mode == "verify":
        (expected,) = values
        verify(directory, bundle, cache, output, expected)
    else:
        raise ValueError("Unknown replay mode")


if __name__ == "__main__":
    main()
