"""Model-free compatibility audit for an explicit offline mixed-suite roster."""

from pathlib import Path

from graybench.contracts import ExtractionPolicy
from graybench.datasets import KNOWN_FINDINGS, load_suite
from graybench.extraction import EXTRACTION_POLICIES
from graybench.identity import identity
from graybench.ledger import StateError
from graybench.mixed_task_conditions import (
    FILE_RECIPES,
    MixedTaskJudge,
    TaskCondition,
    condition_record,
    task_key,
)
from graybench.native_cohort import IMAGE_DIGEST
from graybench.provenance import source_manifest
from graybench.qhe_population import (
    QheSuite,
    describe_offline_population,
    offline_task_keys,
    select_offline_conditions,
)


def audit_offline_roster(
    cache: Path,
    suite: QheSuite,
    conditions: dict[str, TaskCondition],
    *,
    image: str,
    extraction: ExtractionPolicy = "raw_or_single_python_fence_v1",
    parser_image: str | None = None,
) -> dict:
    """Account for all 151 records and bind each configured route without dispatching."""
    pinned = load_suite(suite, cache)
    scope = describe_offline_population(suite)
    expected = set(offline_task_keys(suite))
    conditions = select_offline_conditions(conditions, suite)
    if conditions.keys() - expected:
        raise StateError("Task conditions include keys outside the requested offline suite")
    if not IMAGE_DIGEST.fullmatch(image) or (
        parser_image is not None and not IMAGE_DIGEST.fullmatch(parser_image)
    ):
        raise ValueError("Roster audit requires immutable image digests")
    if parser_image is not None and not any(
        condition.recipe in FILE_RECIPES for condition in conditions.values()
    ):
        raise ValueError("parser_image is only valid for task 82 file recipes")
    if extraction not in EXTRACTION_POLICIES or (
        suite == "hard" and extraction == "exact_prompt_suffix_v1"
    ):
        raise ValueError("Extraction policy is incompatible with the requested suite")
    source = source_manifest()["digest"]
    judge = MixedTaskJudge(
        conditions, image=image, extraction=extraction, parser_image=parser_image
    )
    counts = dict(configured=0, invalid_condition=0, pending_condition=0, excluded_external=0)
    rows = {}
    recorded = condition_record(conditions)
    task_digests, judge_digests = {}, {}
    for task in pinned:
        key = task_key(task)
        number = int(task.public.task_id.rsplit("/", 1)[1])
        row = {
            "source_task_digest": task.digest,
            "known_findings": list(KNOWN_FINDINGS.get(number, ())),
        }
        if key in scope["excluded"]:
            row.update(status="excluded_external", reason=scope["excluded"][key])
        elif key not in conditions:
            row.update(status="pending_condition")
        else:
            row["condition"] = recorded[key]
            try:
                routed = judge.revise(task)
                _, manifest = judge.configuration(routed)
            except ValueError as exc:
                row.update(status="invalid_condition", reason=str(exc))
            else:
                task_digests[key] = routed.digest
                judge_digests[key] = identity(manifest)
                row.update(
                    status="configured",
                    routed_task_digest=task_digests[key],
                    public_task_digest=routed.public.digest,
                    judge_digest=judge_digests[key],
                )
        counts[row["status"]] += 1
        rows[key] = row
    if source_manifest()["digest"] != source:
        raise StateError("Engine source changed during roster audit")
    ready = task_digests.keys() == expected
    return {
        **scope,
        "format": "qhe-offline-mixed-roster-audit-v1",
        "engine_source_digest": source,
        "task_conditions_digest": identity(recorded),
        "image": image,
        "parser_image": parser_image,
        "extraction_policy": extraction,
        "counts": counts,
        "tasks": rows,
        "offline_plan_ready": ready,
        "planned_cohort": (
            {
                "dataset_digest": identity(task_digests),
                "judge_digest": identity(judge_digests),
                "runtime_digest": image.removeprefix("sha256:"),
            }
            if ready
            else None
        ),
        "publication_eligible": False,
    }
