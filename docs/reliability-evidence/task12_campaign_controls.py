"""Qualify the Task 12 controls under two frozen Protected campaigns."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from graybench.campaign_setup import CampaignSetup
from graybench.identity import identity
from graybench.mixed_task_conditions import task_key
from graybench.oracle_review import inspect_oracle_review, run_review
from graybench.task12_revision import TRACK
from task12_controls import probes


def campaign_control_cases(source):
    return tuple(probe for probe in probes(source) if probe.expectation != "unsupported")


class CampaignControlJudge:
    """Route original task keys through the judge built by each frozen plan."""

    def __init__(self, routes):
        self.routes = routes

    def evaluate(self, source, completion):
        judge, routed = self.routes[task_key(source)]
        return judge.evaluate(routed, completion)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("cache", "normal", "hard", "packet", "output"):
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()

    report = json.loads((args.packet / "report.json").read_bytes())
    coverage_bytes = (args.packet / "coverage.json").read_bytes()
    if sha256(coverage_bytes).hexdigest() != report["coverage_sha256"]:
        raise ValueError("Campaign review coverage differs from the packet report")
    coverage = json.loads(coverage_bytes)["tasks"]
    routes, manifests, sources = {}, {}, []
    for suite, plan_path in (("normal", args.normal), ("hard", args.hard)):
        setup = CampaignSetup.model_validate_json(plan_path.read_bytes())
        if (
            setup.protocol.mixed_offline_suite != suite
            or setup.protocol.generation_code_digest != report["source_digest"]
        ):
            raise ValueError(f"Expected the frozen Protected {suite} plan")
        key = f"{suite}/qiskitHumanEval/12"
        routed = next(task for task in setup.tasks(args.cache) if task_key(task) == key)
        judge = setup.judge()
        _, manifest = judge.configuration(routed)
        row = coverage[key]
        if (
            manifest["track"] != TRACK
            or manifest["source_task_digest"] != row["source_task_digest"]
            or manifest["public_contract_digest"] != row["protected_public_digest"]
            or identity(manifest) != row["judge_digest"]
        ):
            raise ValueError(f"Campaign judge differs from the frozen recipe card for {key}")
        routes[key] = (judge, routed)
        manifests[key] = manifest
        sources.append(routed.source)

    run_review(
        sources,
        CampaignControlJudge(routes),
        args.output,
        probes_for=campaign_control_cases,
        declared_judges=manifests,
    )
    result = inspect_oracle_review(args.output, args.cache)
    if not result["source_matches_running_source"] or result["unexpected_outcomes"]:
        raise ValueError("Campaign controls did not reproduce the predeclared expectations")
    print(json.dumps({k: v for k, v in result.items() if k != "controls"}, sort_keys=True))


if __name__ == "__main__":
    main()
