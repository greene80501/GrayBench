"""Protected calibration of the reference and authored controls for a private holdout."""

import ast
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from graybench.contracts import Contract, ExtractionPolicy
from graybench.datasets import JudgeTask
from graybench.extraction import extract
from graybench.graph_rpc import RETURN_REQUIRED
from graybench.holdout import FILE_LIMIT, DeclaredText, HoldoutSplit, _read_private
from graybench.holdout_review import replay_holdout_review_subject
from graybench.identity import identity
from graybench.judgment_evidence import validate_judgment_result
from graybench.native_cohort import task_key
from graybench.provenance import source_manifest
from graybench.reference_scan import inspect_reference_scan, run_evidence_cases
from graybench.signed_admission_reviews import Digest, load_canonical_record
from graybench.upstream import UpstreamJudge
from graybench.upstream_evidence import validate_returned_graph_exchange

PURPOSE = "private holdout preflight"
EVENT_LIMIT = 256 * 1024**2
DEFAULT_EXTRACTION = "unique_entrypoint_fence_v6"
ControlName = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]


class HoldoutControl(Contract):
    task_key: DeclaredText
    name: ControlName
    expected: Literal["pass", "fail"]
    rationale: DeclaredText
    completion: str = Field(min_length=1)


class FrozenHoldoutControl(Contract):
    task_key: DeclaredText
    name: ControlName
    expected: Literal["pass", "fail"]
    control_digest: Digest
    task_digest: Digest
    judge_digest: Digest
    extracted_code_sha256: Digest

    @property
    def key(self):
        return f"{self.task_key}#{self.name}"


class HoldoutPreflightPlan(Contract):
    method: Literal["holdout-preflight-v1"] = "holdout-preflight-v1"
    review_target_digest: Digest
    engine_source_digest: Digest
    control_file_sha256: Digest
    image: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    extraction: ExtractionPolicy
    judge_timeout: float = Field(gt=0, le=3600, allow_inf_nan=False)
    candidate_timeout: float = Field(gt=0, le=3600, allow_inf_nan=False)
    output_limit: int = Field(ge=1024, le=16 * 1024**2)
    cases: tuple[FrozenHoldoutControl, ...] = Field(min_length=1)


CONTROL_FILE = TypeAdapter(Annotated[tuple[HoldoutControl, ...], Field(min_length=1)])


@dataclass(frozen=True)
class _BoundControl:
    frozen: FrozenHoldoutControl
    task: JudgeTask
    completion: str


@dataclass(frozen=True)
class PreparedHoldoutPreflight:
    plan: HoldoutPreflightPlan
    controls: tuple[_BoundControl, ...]
    judge: UpstreamJudge
    split: HoldoutSplit


def load_holdout_preflight_plan(path: Path) -> HoldoutPreflightPlan:
    plan, _ = load_canonical_record(
        HoldoutPreflightPlan, path, FILE_LIMIT, "Holdout preflight plan"
    )
    return plan


def _freeze_controls(tasks, authored, judge, extraction):
    by_task = defaultdict(list)
    for control in authored:
        if control.task_key not in tasks or control.name == "reference":
            raise ValueError("Holdout controls include an unknown task or reserved control name")
        by_task[control.task_key].append(control)
    bound = []
    for key, task in sorted(tasks.items()):
        alternatives = by_task[key]
        if {item.expected for item in alternatives} != {"pass", "fail"}:
            raise ValueError("Each holdout task needs authored pass and fail controls")
        if len({item.name for item in alternatives}) != len(alternatives):
            raise ValueError("Holdout control names must be distinct within a task")
        reference = HoldoutControl(
            task_key=key,
            name="reference",
            expected="pass",
            rationale="Canonical reference from the private split",
            completion=task.canonical_solution,
        )
        try:
            _, manifest = judge.configuration(task)
        except (SyntaxError, StopIteration, RecursionError):
            raise ValueError(
                "The Protected judge needs a complete public function prefix"
            ) from None
        judge_digest = identity(manifest)
        seen = set()
        for control in (reference, *sorted(alternatives, key=lambda item: item.name)):
            extracted = extract(control.completion, task.public, extraction)
            if extracted.error:
                raise ValueError("A holdout control could not be extracted")
            try:
                program = ast.parse(extracted.code)
            except (ValueError, SyntaxError, RecursionError):
                raise ValueError("A holdout control has invalid Python") from None
            if not any(
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == task.public.entry_point
                for node in program.body
            ):
                raise ValueError("Holdout control must define the public entry point")
            shape = identity((extracted.public_prefix, ast.dump(program, include_attributes=False)))
            if shape in seen:
                raise ValueError("Holdout controls must use distinct executable programs")
            seen.add(shape)
            frozen = FrozenHoldoutControl(
                task_key=key,
                name=control.name,
                expected=control.expected,
                control_digest=control.digest,
                task_digest=task.digest,
                judge_digest=judge_digest,
                extracted_code_sha256=sha256(extracted.code.encode()).hexdigest(),
            )
            bound.append(_BoundControl(frozen, task, control.completion))
    return tuple(bound)


def prepare_holdout_preflight(
    target,
    split,
    cache,
    report,
    controls,
    *,
    image,
    extraction=DEFAULT_EXTRACTION,
    judge_timeout=120.0,
    candidate_timeout=120.0,
    output_limit=1024**2,
    development=(),
    docker="docker",
):
    manifest = replay_holdout_review_subject(target, split, cache, report, development=development)
    authored, controls_digest = _read_private(controls, CONTROL_FILE, "Private holdout controls")
    tasks = {task_key(task): task for family in manifest.families for task in family.tasks}
    judge = UpstreamJudge(
        image=image,
        docker=docker,
        timeout=judge_timeout,
        candidate_timeout=candidate_timeout,
        output_limit=output_limit,
        extraction=extraction,
        protocol=4,
        graph_transport="delta-v1",
        graph_call_exception_policy=RETURN_REQUIRED,
    )
    bound = _freeze_controls(tasks, authored, judge, extraction)
    plan = HoldoutPreflightPlan(
        review_target_digest=target.digest,
        engine_source_digest=source_manifest()["digest"],
        control_file_sha256=controls_digest,
        image=image,
        extraction=extraction,
        judge_timeout=judge_timeout,
        candidate_timeout=candidate_timeout,
        output_limit=output_limit,
        cases=tuple(case.frozen for case in bound),
    )
    return PreparedHoldoutPreflight(plan, bound, judge, manifest)


def replay_holdout_preflight(target, split, cache, report, controls, plan_path, *, development=()):
    frozen = load_holdout_preflight_plan(plan_path)
    prepared = prepare_holdout_preflight(
        target,
        split,
        cache,
        report,
        controls,
        image=frozen.image,
        extraction=frozen.extraction,
        judge_timeout=frozen.judge_timeout,
        candidate_timeout=frozen.candidate_timeout,
        output_limit=frozen.output_limit,
        development=development,
    )
    if prepared.plan != frozen:
        raise ValueError("Holdout preflight plan differs from its replayed inputs")
    return prepared


def _event_check(plan, controls, empty_calls):
    by_key = {control.frozen.key: control for control in controls}
    keys = tuple(by_key)
    completed = 0

    def check(event):
        nonlocal completed
        if event["kind"] == "header":
            if (
                event["purpose"] != PURPOSE
                or event["selection"] != {"plan_digest": plan.digest}
                or event["source"] != source_manifest()
                or event["tasks"] != {key: item.frozen.digest for key, item in by_key.items()}
            ):
                raise ValueError("Holdout evidence differs from its frozen preflight plan")
        elif event["kind"] == "started":
            if completed >= len(keys) or event["task_key"] != keys[completed]:
                raise ValueError("Holdout evidence differs from its frozen control order")
        elif event["kind"] == "result":
            item = by_key[event["task_key"]]
            outcome, evidence = event["outcome"], event["evidence"]
            if event["judge_digest"] != item.frozen.judge_digest:
                raise ValueError("Holdout verdict differs from the frozen task judge")
            validate_judgment_result(
                outcome,
                evidence,
                item.frozen.judge_digest,
                completion=item.completion,
                require_completion=True,
            )
            if (
                evidence.get("public_task_digest") != item.task.public.digest
                or evidence.get("extracted_code_sha256") != item.frozen.extracted_code_sha256
            ):
                raise ValueError("Holdout verdict differs from the frozen public task or program")
            if outcome in {"pass", "fail"}:
                calls, transcript = evidence.get("calls"), evidence.get("transcript")
                if (
                    type(calls) is not int
                    or type(transcript) is not list
                    or calls != len(transcript)
                ):
                    raise ValueError("Holdout verdict is missing its returned call evidence")
                for sequence, exchange in enumerate(transcript, 1):
                    validate_returned_graph_exchange(sequence, exchange)
                if calls == 0:
                    empty_calls.add(item.frozen.key)
            completed += 1

    return check


def verify_holdout_preflight(plan, controls, evidence_path: Path):
    empty_calls = set()
    scan = inspect_reference_scan(
        evidence_path,
        check_event=_event_check(plan, controls, empty_calls),
        allow_resume=True,
        max_event_bytes=EVENT_LIMIT,
    )
    mismatches = sum(
        scan["results"].get(case.key) != case.expected or case.key in empty_calls
        for case in plan.cases
        if case.key in scan["results"]
    )
    status = "incomplete"
    if scan["complete"]:
        status = "control_mismatch" if mismatches else "passed"
    return {
        "state": status,
        "plan_digest": plan.digest,
        "review_target_digest": plan.review_target_digest,
        "evidence_sha256": scan["file_sha256"],
        "evidence_chain_head": scan["chain_head"],
        "planned_controls": len(plan.cases),
        "completed_controls": len(scan["results"]),
        "outcomes": dict(Counter(scan["results"].values())),
        "mismatched_controls": mismatches,
        "completed_without_candidate_call": len(empty_calls),
        "provider_requests": 0,
        "publication_eligible": False,
    }


def run_holdout_preflight(
    plan, controls, judge, evidence_path: Path, *, resume_from: Path | None = None
):
    run_evidence_cases(
        [(item.frozen.key, item.frozen.digest, item) for item in controls],
        lambda item: judge.evaluate(item.task, item.completion),
        evidence_path,
        purpose=PURPOSE,
        selection={"plan_digest": plan.digest},
        expected_source_digest=plan.engine_source_digest,
        max_event_bytes=EVENT_LIMIT,
        resume_from=resume_from,
        check_resume_event=_event_check(plan, controls, set()),
    )
    return verify_holdout_preflight(plan, controls, evidence_path)
