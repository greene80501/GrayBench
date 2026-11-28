"""Predeclared output-cap diagnostics from frozen setups and retained HTTP responses."""

import hashlib
from collections import Counter
from typing import Annotated, Literal

from pydantic import Field

from graybench.campaign_setup import host_contract
from graybench.comparison import frozen_public_tasks
from graybench.contracts import Contract, Generation, Observation, PreparedRequest
from graybench.identity import canonical, identity
from graybench.ledger import StateError
from graybench.model_discovery import discovery_identity
from graybench.provenance import source_manifest
from graybench.providers import adapter, prepared_discovery
from graybench.request_evidence import CAPTURE_VERSION, request_evidence_binding
from graybench.response_evidence import verify_response_capture
from graybench.transport import parse_provider_json

CAP_PATHS = {
    "openai-chat": {
        "max_completion_tokens": ("max_completion_tokens",),
        "max_tokens": ("max_tokens",),
    },
    "openai-responses": {"max_output_tokens": ("max_output_tokens",)},
    "gemini": {"maxOutputTokens": ("generationConfig", "maxOutputTokens")},
    "ollama": {"num_predict": ("options", "num_predict")},
}
FINISH_CLASSES = (
    "reported_limit",
    "ordinary_stop",
    "other_finish",
    "unknown_finish",
    "unreturned",
)
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class BudgetCondition(Contract):
    cap: int = Field(gt=0)
    setup_digest: Digest
    protocol_digest: Digest


class BudgetLadder(Contract):
    method: Literal["reported-output-limit-ladder-v1"] = "reported-output-limit-ladder-v1"
    adapter: str
    setting: str
    conditions: tuple[BudgetCondition, ...] = Field(min_length=2)
    task_keys: tuple[str, ...] = Field(min_length=1)
    families: tuple[str, ...] = Field(min_length=1)
    target_setup_digest: Digest | None = None
    target_families: tuple[str, ...] = ()
    repeats: int = Field(gt=0)
    max_limit_finishes: int = Field(ge=0)
    masked_request_digest: Digest
    analysis_source: Digest


class BudgetRunInput(Contract):
    ledger: str = Field(min_length=1)
    run_id: str = Field(min_length=1)


def _cap(protocol):
    names = CAP_PATHS.get(protocol.model.adapter)
    if names is None:
        raise StateError("No documented output budget route for this adapter")
    selected = [setting for setting in protocol.model.settings if setting.name in names]
    if len(selected) != 1:
        raise StateError("Each stage needs one explicit output cap")
    chosen = selected[0]
    if type(chosen.value) is not int or chosen.value <= 0:
        raise StateError("The requested output cap must be a positive integer")
    profile = protocol.model.capability_profile
    if (
        profile is not None
        and profile.output_token_limit is not None
        and chosen.value > profile.output_token_limit
    ):
        raise StateError("Requested cap exceeds the frozen capability limit")
    return chosen.name, chosen.value, names[chosen.name]


def _masked_setup(setup, setting):
    value = setup.model_dump(mode="json")
    # Probe evidence may be specific to a cap. It remains bound by setup_digest.
    value.pop("capability_probes", None)
    protocol = value["protocol"]
    del protocol["name"], protocol["request_digests"]
    model = protocol["model"]
    model.pop("capability_profile", None)
    model["settings"] = sorted(
        (record for record in model["settings"] if record["name"] != setting),
        key=lambda record: record["name"],
    )
    return value


def _masked_requests(protocol, public, path, cap):
    provider = adapter(protocol.model.adapter)
    requests = {}
    for key, task in public.items():
        request = provider.prepare(protocol.model, task, protocol.system_prompt)
        if request.digest != protocol.request_digests.get(key):
            raise StateError("Budget request differs from its frozen public task")
        record = request.model_dump(mode="json")
        record.pop("capability_profile_digest", None)
        del record["setting_evidence"]
        parent = record["body"]
        for field in path[:-1]:
            parent = parent.get(field) if type(parent) is dict else None
        if type(parent) is not dict or canonical(parent.pop(path[-1], None)) != canonical(cap):
            raise StateError("Prepared request does not send the exact declared budget value")
        requests[key] = record
    return identity(requests)


def make_budget_ladder(stages, *, max_limit_finishes, target=None):
    stages = tuple(stages)
    if len(stages) < 2:
        raise StateError("An output budget ladder needs at least two setups")
    base = stages[0][0].protocol
    setting, _, path = _cap(base)
    expected_setup = canonical(_masked_setup(stages[0][0], setting))
    source = source_manifest()["digest"]
    expected_requests = families = None
    conditions = []
    for setup, tasks in stages:
        protocol = setup.protocol
        name, cap, location = _cap(protocol)
        if (
            protocol.schema_version != "3.3"
            or protocol.retry.max_attempts != 1
            or protocol.adapter_code_manifest is None
            or protocol.generation_code_digest != source
            or protocol.analysis_digest != source
        ):
            raise StateError(
                "Budget ladders require current source, attempt timing and one dispatch"
            )
        if (name, location) != (setting, path) or canonical(
            _masked_setup(setup, name)
        ) != expected_setup:
            raise StateError(
                "Budget setups may vary only the output cap and its capability evidence"
            )
        if conditions and cap <= conditions[-1].cap:
            raise StateError("Budget caps must be strictly increasing")
        public = frozen_public_tasks(protocol, tasks)
        masked = _masked_requests(protocol, public, path, cap)
        if expected_requests is None:
            expected_requests = masked
            families = tuple(sorted({task.family_id for task in public.values()}))
        elif masked != expected_requests:
            raise StateError("Prepared HTTP requests differ outside the output cap")
        conditions.append(
            BudgetCondition(cap=cap, setup_digest=setup.digest, protocol_digest=protocol.digest)
        )
    planned = len(base.task_keys) * base.repeats
    if type(max_limit_finishes) is not int or not 0 <= max_limit_finishes <= planned:
        raise StateError("The declared maximum limit finishes must fit the frozen sample count")
    target_digest, target_families = None, ()
    if target is not None:
        setup, tasks = target
        public = frozen_public_tasks(setup.protocol, tasks)
        target_families = tuple(sorted({task.family_id for task in public.values()}))
        overlap = sorted(set(families) & set(target_families))
        if overlap:
            raise StateError("Development and target task families overlap: " + ", ".join(overlap))
        target_digest = setup.digest
    return BudgetLadder(
        adapter=base.model.adapter,
        setting=setting,
        conditions=tuple(conditions),
        task_keys=base.task_keys,
        families=families,
        target_setup_digest=target_digest,
        target_families=target_families,
        repeats=base.repeats,
        max_limit_finishes=max_limit_finishes,
        masked_request_digest=expected_requests,
        analysis_source=source,
    )


def classify_finish(provider, generation, raw):
    reason = generation.finish_reason
    meta = generation.metadata
    detail = None
    auxiliary = bool(meta.get("tool_calls") or meta.get("refusal") or meta.get("refusals"))
    if provider == "openai-responses":
        details = meta.get("incomplete_details")
        detail = details.get("reason") if type(details) is dict else None
        auxiliary |= any(
            item.get("type") not in {"message", "reasoning"} for item in raw.get("output", ())
        )
        limit = reason == "incomplete" and detail == "max_output_tokens"
        ordinary = reason == "completed" and details is None
        other = reason == "incomplete" and detail == "content_filter"
    elif provider == "gemini":
        feedback = meta.get("promptFeedback")
        detail = feedback.get("blockReason") if type(feedback) is dict else None
        auxiliary |= bool(detail) or any(
            "functionCall" in part or "executableCode" in part
            for candidate in raw.get("candidates", ())
            for part in (candidate.get("content") or {}).get("parts", ())
        )
        limit = reason == "MAX_TOKENS"
        ordinary = reason == "STOP"
        other = reason in {
            "SAFETY",
            "RECITATION",
            "BLOCKLIST",
            "PROHIBITED_CONTENT",
            "LANGUAGE",
            "SPII",
            "OTHER",
            "MALFORMED_FUNCTION_CALL",
            "UNEXPECTED_TOOL_CALL",
            "prompt_blocked",
        }
    else:
        limit = reason == "length"
        ordinary = reason == "stop"
        other = reason in {"content_filter", "tool_calls", "function_call"}
    if limit:
        category = "reported_limit"
    elif auxiliary or other or (ordinary and not generation.text.strip()):
        category = "other_finish"
    else:
        category = "ordinary_stop" if ordinary else "unknown_finish"
    return {
        "finish_class": category,
        "finish_detail": detail if type(detail) is str else None,
        "non_answer_signal": auxiliary,
    }


def _retained_answer(ledger, row, protocol, provider):
    generation = Generation.model_validate_json(canonical(ledger.blob(row["generation"])))
    request = PreparedRequest.model_validate_json(canonical(ledger.blob(row["request"])))
    evidence = ledger.blob(row["evidence"])
    raw = evidence.get("response_body")
    if request_evidence_binding(request, protocol.model, evidence) != "bound" or raw is None:
        return generation, None
    if type(raw) is not str or "error" in evidence or row["http_status"] not in range(200, 300):
        raise StateError("Returned budget response contradicts its HTTP capture")
    try:
        verify_response_capture(evidence, complete=True, label="Budget response")
        decoded = parse_provider_json(raw)
        reloaded = provider.parse(decoded)
    except (ValueError, TypeError, AttributeError, IndexError, KeyError) as exc:
        raise StateError("Could not replay the returned provider response") from exc
    if canonical(generation.model_dump(mode="json")) != canonical(reloaded.model_dump(mode="json")):
        raise StateError("Returned budget response differs from its stored generation")
    return generation, decoded


def _verified_metadata(ledger, run_id, protocol, provider):
    rows = ledger.db.execute(
        "SELECT id,content,recorded_at FROM model_observations WHERE run_id=? ORDER BY id",
        (run_id,),
    ).fetchall()
    model = protocol.model
    operations, headers, credential_names = prepared_discovery(model, provider)
    for row in rows:
        record = ledger.blob(row["content"])
        observations = [
            Observation.model_validate_json(canonical(value)) for value in record["observations"]
        ]
        if record["model_spec_digest"] != model.digest or len(observations) != len(operations):
            raise StateError("Budget discovery does not match its scheduled metadata reads")
        for observed, (method, path, body) in zip(observations, operations, strict=True):
            evidence = observed.evidence
            content = b"" if body is None else canonical(body)
            expected = {
                "request_capture_version": CAPTURE_VERSION,
                "adapter_code_digest": identity(protocol.adapter_code_manifest),
                "base_url": model.base_url,
                "path": path,
                "method": method,
                "request_body": body,
                "request_content_bytes": len(content),
                "request_content_sha256": hashlib.sha256(content).hexdigest(),
                "request_public_headers": headers,
                "auth_header_names": list(credential_names),
                "credential_scope_id": model.credential_scope_id,
            }
            if observed.name != path or any(
                key not in evidence or canonical(evidence[key]) != canonical(value)
                for key, value in expected.items()
            ):
                raise StateError("Budget discovery request differs from its frozen metadata read")
            if observed.status == "observed":
                if evidence.get("http_status") != 200 or "error" in evidence:
                    raise StateError("Observed budget discovery contradicts its HTTP capture")
                try:
                    raw = verify_response_capture(evidence, complete=True, label="Budget discovery")
                    if canonical(parse_provider_json(raw)) != canonical(observed.value):
                        raise ValueError("Parsed observation differs from its retained bytes")
                except (ValueError, TypeError, RecursionError) as exc:
                    raise StateError("Could not replay captured budget discovery") from exc
        if canonical(discovery_identity(model, observations)) != canonical(record["identity"]):
            raise StateError("Saved budget discovery identity differs from captured observations")
    return [dict(row) for row in rows]


def _verified_host(context, protocol):
    if context.get("host_contract") is None or context.get("environment") is None:
        return None
    try:
        host = host_contract(context["environment"])
        if host["source"]["digest"] != protocol.generation_code_digest or canonical(
            host
        ) != canonical(context["host_contract"]):
            raise ValueError("Host context differs from its recorded environment")
    except (KeyError, TypeError, ValueError) as exc:
        raise StateError("Budget run host context is inconsistent") from exc
    return identity(host)


def _stage_report(condition, setup, ledger, run_id, *, threshold):
    protocol = setup.protocol
    ledger.db.execute("BEGIN")
    try:
        context = ledger.context(run_id)
        if ledger.protocol(run_id).digest != condition.protocol_digest or canonical(
            context.get("setup")
        ) != canonical(setup.model_dump(mode="json")):
            raise StateError("Budget run does not match its frozen setup")
        summary = ledger.summary(run_id)
        rows = ledger.db.execute(
            "SELECT s.id AS sample,s.task_key,s.replicate,a.id AS attempt,a.request,a.started_at,"
            "b.attempt_id AS aborted,b.recorded_at AS abort_at,b.pre_age_seconds AS abort_age,"
            "d.kind,d.http_status,d.evidence,d.finished_at,g.content AS generation,"
            "pre.observation_id AS pre_observation,post.observation_id AS post_observation,"
            "pc.checked_at,pc.gap_seconds FROM samples s "
            "LEFT JOIN attempts a ON a.sample_id=s.id "
            "LEFT JOIN attempt_dispatch_aborts b ON b.attempt_id=a.id "
            "LEFT JOIN deliveries d ON d.attempt_id=a.id "
            "LEFT JOIN attempt_observations pre ON pre.attempt_id=a.id AND pre.phase='pre' "
            "LEFT JOIN attempt_observations post ON post.attempt_id=a.id AND post.phase='post' "
            "LEFT JOIN post_observation_checks pc ON pc.attempt_id=a.id "
            "LEFT JOIN generations g ON g.sample_id=s.id WHERE s.run_id=? "
            "ORDER BY s.task_key,s.replicate",
            (run_id,),
        ).fetchall()
        expected = {(key, r) for key in protocol.task_keys for r in range(protocol.repeats)}
        actual = {(row["task_key"], row["replicate"]) for row in rows}
        if len(rows) != len(expected) or actual != expected:
            raise StateError("Budget evidence must account for every frozen slot exactly once")
        provider = adapter(protocol.model.adapter)
        discovery_rows = _verified_metadata(ledger, run_id, protocol, provider)
        host_digest = _verified_host(context, protocol)
        evidence_digest = identity(
            {
                "protocol": protocol.digest,
                "context": identity(context),
                "slots": [dict(row) for row in rows],
                "observations": discovery_rows,
                "abandonment": summary.get("run_abandonment"),
            }
        )
        slots, fingerprints = [], set()
        for row in rows:
            generation, raw = (
                _retained_answer(ledger, row, protocol, provider)
                if row["generation"] is not None
                else (None, None)
            )
            finish = (
                classify_finish(protocol.model.adapter, generation, raw)
                if raw is not None
                else {
                    "finish_class": "unreturned" if generation is None else "unknown_finish",
                    "finish_detail": None,
                    "non_answer_signal": None,
                }
            )
            fingerprint = generation.metadata.get("system_fingerprint") if generation else None
            if type(fingerprint) is str and fingerprint:
                fingerprints.add(fingerprint)
            slots.append(
                {
                    "task_key": row["task_key"],
                    "replicate": row["replicate"],
                    "attempt_id": row["attempt"],
                    "request_digest": row["request"],
                    "delivery": row["kind"]
                    or (
                        "aborted"
                        if row["aborted"]
                        else "unresolved"
                        if row["attempt"]
                        else "not_dispatched"
                    ),
                    "http_status": row["http_status"],
                    "delivery_evidence_digest": row["evidence"],
                    "generation_digest": row["generation"],
                    **finish,
                    "finish_reason": generation.finish_reason if generation else None,
                    "empty_answer": not generation.text.strip() if generation else None,
                    "reported_usage": generation.usage if generation else None,
                }
            )
    finally:
        ledger.db.execute("ROLLBACK")
    counted = Counter(row["finish_class"] for row in slots)
    counts = {name: counted[name] for name in FINISH_CLASSES}
    discovery = summary["model_discovery"]
    observed_names = summary["model_identity"]["observed_names"]
    blockers = [
        name
        for condition, name in (
            ("run_abandonment" in summary, "run_abandoned"),
            (host_digest is None, "host_context_unbound"),
            (bool(counts["unreturned"]), "unreturned_samples"),
            (bool(counts["other_finish"] or counts["unknown_finish"]), "unclassified_finishes"),
            (any(slot["non_answer_signal"] for slot in slots), "non_answer_signal"),
            (discovery["status"] != "stable_observed", "model_discovery_unresolved"),
            (
                summary["model_identity"]["status"] != "matched_declared_names"
                or len(observed_names) != 1,
                "returned_model_unresolved",
            ),
            (
                summary["attempt_model_observations"]["status"] != "complete",
                "attempt_observations_unresolved",
            ),
        )
        if condition
    ]
    return {
        **condition.model_dump(mode="json"),
        "run_id": run_id,
        "generation_evidence_digest": evidence_digest,
        "planned_samples": len(expected),
        "finish_counts": counts,
        "slots": slots,
        "model_discovery_digest": discovery.get("digest"),
        "returned_models": observed_names,
        "reported_system_fingerprints": sorted(fingerprints),
        "host_contract_digest": host_digest,
        "blockers": blockers,
        "meets_limit_rule": counts["reported_limit"] <= threshold if not blockers else None,
    }


def report_budget_ladder(plan, cases, *, target=None):
    cases = tuple(cases)
    replay = make_budget_ladder(
        ((setup, tasks) for setup, tasks, _, _ in cases),
        max_limit_finishes=plan.max_limit_finishes,
        target=target,
    )
    if canonical(plan.model_dump(mode="json")) != canonical(replay.model_dump(mode="json")):
        raise StateError("Budget study differs from its frozen plan")
    if len({run for _, _, _, run in cases}) != len(cases):
        raise StateError("Each budget stage needs a distinct run")
    stages = [
        _stage_report(condition, setup, ledger, run, threshold=plan.max_limit_finishes)
        for condition, (setup, _, ledger, run) in zip(plan.conditions, cases, strict=True)
    ]
    discoveries = {stage["model_discovery_digest"] for stage in stages} - {None}
    models = {name for stage in stages for name in stage["returned_models"]}
    fingerprints = {value for stage in stages for value in stage["reported_system_fingerprints"]}
    hosts = {stage["host_contract_digest"] for stage in stages} - {None}
    blockers = [
        label
        for values, label in (
            (discoveries, "model_discovery_changed"),
            (models, "returned_model_changed"),
            (fingerprints, "provider_system_fingerprint_changed"),
            (hosts, "host_contract_changed"),
        )
        if len(values) > 1
    ]
    conclusive = not blockers and all(not stage["blockers"] for stage in stages)
    return {
        "method": plan.method,
        "plan_digest": plan.digest,
        "preregistration": "timing_not_attested",
        "status": "observed_diagnostic" if conclusive else "inconclusive",
        "comparison_blockers": blockers,
        "target_disjointness": "declared_target_families_disjoint"
        if target
        else "target_not_supplied",
        "lowest_tested_cap_meeting_rule": next(
            (stage["cap"] for stage in stages if stage["meets_limit_rule"]), None
        )
        if conclusive
        else None,
        "stages": stages,
        "publication_eligible": False,
    }
