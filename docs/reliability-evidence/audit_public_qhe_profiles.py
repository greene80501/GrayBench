"""Compare current public and Protected task prompts and freeze both Protected request rosters."""

import argparse
from pathlib import Path

from current_release_audit import audit
from graybench.campaign_setup import build_setup
from graybench.contracts import ModelSpec
from graybench.datasets import load_suite
from graybench.identity import canonical, identity
from graybench.mixed_task_conditions import TASK_CONDITIONS, task_key
from graybench.provenance import source_manifest
from graybench.qhe_population import select_offline_conditions
from graybench.task_admission import build_pending_inventory

ROOT = Path(__file__).resolve().parents[2]
IMAGE = "sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac"
PARSER_IMAGE = "sha256:91e10653e197a3811829f66abfab56c273830e18c0e6e205ee358a9b7cb8d356"


def build(cache, output):
    output.mkdir(exist_ok=False)
    inventory = build_pending_inventory(cache)
    record = output / "inventory.json"
    record.write_bytes(canonical(inventory.model_dump(mode="json")))
    original = audit(cache, record)
    source = ROOT / "engine/examples/qhe-protected-development-conditions.json"
    conditions = TASK_CONDITIONS.validate_json(source.read_bytes())
    model = ModelSpec(
        adapter="ollama", model="local-unsubmitted-qualification", base_url="http://127.0.0.1:11434"
    )
    protected = {}
    for suite in ("normal", "hard"):
        selected = select_offline_conditions(conditions, suite)
        tasks = tuple(task for task in load_suite(suite, cache) if task_key(task) in selected)
        setup = build_setup(
            f"current-{suite}-offline",
            model,
            tasks,
            IMAGE,
            task_conditions=selected,
            offline_suite=suite,
            parser_image=PARSER_IMAGE,
            extraction="unique_entrypoint_fence_v6",
        )
        active = setup.tasks(cache)
        if len(active) != 143:
            raise ValueError("Audit requires all 143 offline tasks per suite")
        judge = setup.judge()
        changed = [
            task_key(task) for task in active if task.source.public.prompt != task.public.prompt
        ]
        protected[suite] = {
            "setup_digest": setup.digest,
            "routed_tasks": len(active),
            "changed_public_prompts": changed,
            "same_public_prompt_count": len(active) - len(changed),
            "conditions_digest": setup.protocol.task_conditions_digest,
            "request_roster_digest": identity(setup.protocol.request_digests),
            "judge_roster_digest": setup.protocol.judge_digest,
            "density_judge_digests": {
                task_key(task): identity(judge.configuration(task)[1])
                for task in active
                if task.public.task_id.rsplit("/", 1)[1] in {"137", "138", "144"}
            },
        }
        (output / f"{suite}.json").write_bytes(canonical(setup.model_dump(mode="json")))
    report = {
        "schema": "graybench_current_public_qhe_audit_v1",
        "source_digest": source_manifest()["digest"],
        "baseline_public": original,
        "protected_offline": protected,
        "provider_requests": 0,
        "publication_eligible": False,
    }
    (output / "report.json").write_bytes(canonical(report))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(canonical(build(args.cache, args.output)).decode())


if __name__ == "__main__":
    main()
