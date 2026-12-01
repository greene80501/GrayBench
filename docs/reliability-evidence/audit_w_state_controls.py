"""Isolated Task 66 audit bound to the two frozen Protected campaign judges."""

import argparse
import json
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path

from graybench.campaign_runner import bind_campaign_runtime
from graybench.cli import _load_analysis_setup
from graybench.identity import canonical, identity
from graybench.oracle_review import inspect_oracle_review, run_review
from graybench.provenance import source_manifest
from task66_state_controls import probes


class BoundWJudge:
    def __init__(self, judges, tasks):
        self.judges = judges
        self.tasks = tasks

    def configuration(self, task):
        suite = task.public.suite
        return self.judges[suite].configuration(self.tasks[suite])

    def evaluate(self, task, completion):
        suite = task.public.suite
        return self.judges[suite].evaluate(self.tasks[suite], completion)


def plan_and_bind(args, runtime):
    coverage_bytes = args.coverage.read_bytes()
    coverage = json.loads(coverage_bytes)
    source = source_manifest()["digest"]
    if coverage["engine_source_digest"] != source:
        raise ValueError("Coverage is bound to different engine source")
    judges, tasks, manifests, conditions = {}, {}, {}, {}
    for suite, path in (("normal", args.normal), ("hard", args.hard)):
        raw = path.read_bytes()
        setup, routed = _load_analysis_setup(raw, args.cache)
        key = f"{suite}/qiskitHumanEval/66"
        if setup.protocol.mixed_offline_suite != suite or len(routed) != 143:
            raise ValueError(f"Expected the complete {suite} offline plan")
        (task,) = (
            task for task in routed if task.public.task_id == "qiskitHumanEval/66"
        )
        if task.public.suite != suite:
            raise ValueError(f"Incorrect suite for {key}")
        judge = setup.judge(runtime)
        _, manifest = judge.configuration(task)
        archived = coverage["tasks"][key]
        if (
            archived["source_task_digest"] != task.source.digest
            or archived["protected_public_digest"] != task.public.digest
            or archived["judge_digest"] != identity(manifest)
        ):
            raise ValueError(
                f"Current judge does not match the review packet for {key}"
            )
        witnesses = probes(task.source)
        if (
            len(witnesses) != 42
            or Counter(p.expectation for p in witnesses)
            != {
                "pass": 16,
                "fail": 26,
            }
            or len({p.name for p in witnesses}) != 42
        ):
            raise ValueError(f"Changed Task 66 witness inventory for {key}")
        conditions[key] = {
            "setup_sha256": sha256(raw).hexdigest(),
            "judge_digest": archived["judge_digest"],
            "image": setup.image,
            "public_digest": task.public.digest,
            "witnesses": {
                p.name: {
                    "outcome": p.expectation,
                    "completion_sha256": sha256(p.completion.encode()).hexdigest(),
                }
                for p in witnesses
            },
        }
        judges[suite] = judge
        tasks[suite] = task
        manifests[key] = manifest
    plan = {
        "schema": "frozen-w-state-campaign-witnesses-v1",
        "source": source,
        "coverage_sha256": sha256(coverage_bytes).hexdigest(),
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "fixture_script_sha256": sha256(
            Path(__file__).with_name("task66_state_controls.py").read_bytes()
        ).hexdigest(),
        "conditions": conditions,
    }
    return (
        plan,
        BoundWJudge(judges, tasks),
        tuple(t.source for t in tasks.values()),
        manifests,
    )


def report(args, plan):
    result = inspect_oracle_review(args.out / "controls.jsonl", args.cache)
    data = (args.out / "controls.jsonl").read_bytes()
    events = [json.loads(line)["event"] for line in data.splitlines()]
    want = {
        f"{task_key}/{name}": (case, condition["judge_digest"])
        for task_key, condition in plan["conditions"].items()
        for name, case in condition["witnesses"].items()
    }
    header = events[0]
    planned = header["selection"]["cases"]
    if set(planned) != set(want) or header["source"]["digest"] != plan["source"]:
        raise ValueError("Evidence roster or engine source differs from frozen plan")
    for key, metadata in planned.items():
        case, _ = want[key]
        if (
            metadata["expectation"] != case["outcome"]
            or sha256(metadata["completion"].encode()).hexdigest()
            != case["completion_sha256"]
        ):
            raise ValueError(f"Wrong frozen expectation or completion for {key}")
    actual = {event["task_key"]: event for event in events if event["kind"] == "result"}
    if set(actual) != set(want) or any(
        event["judge_digest"] != want[key][1] for key, event in actual.items()
    ):
        raise ValueError("Evidence does not cover the exact frozen judges")
    summary = {
        "schema": plan["schema"],
        "plan_sha256": sha256(canonical(plan)).hexdigest(),
        "evidence_sha256": sha256(data).hexdigest(),
        "verified_log": result,
        "provider_requests": 0,
        "independent_review": False,
        "publication_eligible": False,
    }
    print(
        json.dumps(
            {k: v for k, v in result.items() if not isinstance(v, (dict, list))},
            sort_keys=True,
        ),
        flush=True,
    )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "run", "verify"))
    for key in ("cache", "normal", "hard", "coverage", "out"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--plan-sha256")
    args = parser.parse_args()
    with ExitStack() as resources:
        docker = (
            bind_campaign_runtime("docker", resources)
            if args.mode == "run"
            else "docker"
        )
        plan, judge, tasks, manifests = plan_and_bind(args, docker)
        raw = canonical(plan)
        digest = sha256(raw).hexdigest()
        p = args.out / "bound-plan.json"
        if args.mode == "plan":
            with p.open("xb") as stream:
                stream.write(raw)
            print(digest)
            return
        if digest != args.plan_sha256 or p.read_bytes() != raw:
            raise ValueError("Frozen Task 66 plan verification failed")
        if args.mode == "run":
            run_review(
                tasks,
                judge,
                args.out / "controls.jsonl",
                probes_for=probes,
                declared_judges=manifests,
            )
        summary = canonical(report(args, plan))
        r = args.out / "verified.json"
        if args.mode == "run":
            with r.open("xb") as stream:
                stream.write(summary)
        elif r.read_bytes() != summary:
            raise ValueError("Portable W-state review differs from its saved report")


if __name__ == "__main__":
    main()
