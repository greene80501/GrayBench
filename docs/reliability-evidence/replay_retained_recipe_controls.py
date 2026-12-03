"""Replay retained authored controls under the frozen Protected plans."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from graybench.bundle_signature import read_regular_file
from graybench.campaign_setup import CampaignSetup
from graybench.extraction import extract
from graybench.identity import canonical, identity
from graybench.mixed_task_conditions import RecipeCondition, ValueCondition, task_key
from graybench.oracle_review import Probe, inspect_oracle_review, run_review
from graybench.provenance import source_manifest

LIMIT = 64 * 1024**2


def freeze(cache, normal, hard, prior_logs, *, task_keys=(), scope="recipe"):
    selected = set(task_keys)
    if len(selected) != len(task_keys):
        raise ValueError("Duplicate task selection")
    condition_type = RecipeCondition if scope == "recipe" else ValueCondition
    source = source_manifest()["digest"]
    routes = {}
    for suite, path in (("normal", normal), ("hard", hard)):
        setup = CampaignSetup.model_validate_json(path.read_bytes())
        protocol = setup.protocol
        if protocol.generation_code_digest != source or protocol.mixed_offline_suite != suite:
            raise ValueError(f"Supply the frozen full Protected plan for {suite}")
        judge = setup.judge()
        routes.update(
            (task_key(task), (task, judge, protocol.extraction))
            for task in setup.tasks(cache)
            if isinstance(task.condition, condition_type)
        )

    schedules, manifests, prior_digests = {}, {}, set()
    for path in prior_logs:
        inspected = inspect_oracle_review(path, cache)
        raw = read_regular_file(path, limit=LIMIT, label="Retained recipe controls")
        digest = sha256(raw).hexdigest()
        if inspected["file_sha256"] != digest or inspected["unexpected_outcomes"]:
            raise ValueError("Retained control log changed or recorded an unexpected outcome")
        if digest in prior_digests:
            raise ValueError("Duplicate retained recipe control log")
        prior_digests.add(digest)
        selection = json.loads(raw.split(b"\n", 1)[0])["event"]["selection"]
        controls = inspected["controls"]
        if selected:
            controls = [control for control in controls if control["task_key"] in selected]
            if not controls:
                raise ValueError("Retained control log contains no selected tasks")
        for control in controls:
            key, case = control["case_key"].rsplit("/", 1)
            if (
                key not in routes
                or not control["judge_manifest_verified"]
                or not control["judge_predeclared"]
            ):
                raise ValueError(f"Retained control has no frozen {scope} binding: {key}/{case}")
            task, judge, policy = routes[key]
            if key not in manifests:
                _, manifests[key] = judge.configuration(task)
            manifest = manifests[key]
            prior = selection["declared_judges"][key]
            if scope == "value":
                if prior != manifest:
                    raise ValueError(f"The frozen value judge or case roster changed: {key}")
                prior_policy = prior["case_input_contract"]["extraction"]
            elif (
                any(
                    prior.get(field) != manifest.get(field)
                    for field in ("track", "source_task_digest", "public_contract_digest")
                )
                or manifest["track"] != task.condition.recipe
            ):
                raise ValueError(f"The frozen recipe or public contract changed: {key}")
            else:
                prior_policy = prior.get(
                    "extraction_policy", prior.get("inner", {}).get("extraction_policy")
                )
            saved = selection["cases"][control["case_key"]]
            completion = saved["completion"]
            if not isinstance(prior_policy, str):
                raise ValueError(f"Retained extraction policy is unavailable: {key}")
            before = extract(completion, task.public, prior_policy)
            after = extract(completion, task.public, policy)
            if (before.code, before.public_prefix, before.error) != (
                after.code,
                after.public_prefix,
                after.error,
            ):
                raise ValueError(f"Extracted source changed: {key}/{case}")
            probes = schedules.setdefault(key, {})
            if case in probes:
                raise ValueError(f"Duplicate retained control: {key}/{case}")
            probes[case] = Probe(case, saved["expectation"], saved["rationale"], completion)
    if not schedules:
        raise ValueError(f"No retained {scope} controls")
    if selected and selected != schedules.keys():
        raise ValueError(f"Missing selected {scope} tasks: {sorted(selected - schedules.keys())}")
    return routes, schedules, manifests, sorted(prior_digests)


def verify(cache, path, routes, schedules, manifests, prior_digests, *, scope="recipe"):
    report = inspect_oracle_review(path, cache)
    expected = {
        f"{key}/{name}": identity(
            {
                "task_digest": routes[key][0].source.digest,
                "expectation": probe.expectation,
                "rationale": probe.rationale,
                "completion": probe.completion,
            }
        )
        for key, probes in schedules.items()
        for name, probe in probes.items()
    }
    controls = report["controls"]
    if (
        not report["source_matches_running_source"]
        or report["unexpected_outcomes"]
        or expected != {row["case_key"]: row["case_digest"] for row in controls}
        or any(
            not row["judge_predeclared"]
            or row["judge_digest"] != identity(manifests[row["task_key"]])
            for row in controls
        )
    ):
        raise ValueError("Observed recipe verdicts differ from the frozen controls or judges")
    return {
        "schema": f"graybench_retained_{scope}_control_replay_v1",
        "source_digest": report["source_digest"],
        "retained_log_digests": prior_digests,
        "control_log_sha256": report["file_sha256"],
        "controls": report["control_count"],
        "outcomes": Counter(row["actual"] for row in controls),
        "judges": {key: identity(manifest) for key, manifest in sorted(manifests.items())},
        "provider_requests": 0,
        "publication_eligible": False,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("run", "verify"))
    for name in ("cache", "normal", "hard", "log"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--prior-log", action="append", type=Path, required=True)
    cli.add_argument("--task", action="append", default=[], help="Exact task key (repeatable)")
    cli.add_argument("--scope", choices=("recipe", "value"), default="recipe")
    args = cli.parse_args()
    frozen = freeze(
        args.cache, args.normal, args.hard, args.prior_log, task_keys=args.task, scope=args.scope
    )
    routes, schedules, manifests, _ = frozen
    if args.mode == "run":

        class FrozenRecipeJudge:
            def evaluate(self, source, completion):
                task, judge, _ = routes[task_key(source)]
                return judge.evaluate(task, completion)

        run_review(
            [routes[key][0].source for key in sorted(schedules)],
            FrozenRecipeJudge(),
            args.log,
            probes_for=lambda source: tuple(schedules[task_key(source)].values()),
            declared_judges=manifests,
        )
    print(canonical(verify(args.cache, args.log, *frozen, scope=args.scope)).decode())


if __name__ == "__main__":
    main()
