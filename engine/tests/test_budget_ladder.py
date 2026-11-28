from dataclasses import dataclass, replace

import httpx
import pytest

from graybench.budget_ladder import classify_finish, make_budget_ladder, report_budget_ladder
from graybench.campaign import GenerationRunner
from graybench.campaign_setup import build_setup, execution_context
from graybench.contracts import Generation, Setting
from graybench.datasets import JudgeTask
from graybench.identity import canonical
from graybench.ledger import StateError
from graybench.providers import adapter
from graybench.transport import Transport

IMAGE = "sha256:" + "a" * 64


def private(public):
    return JudgeTask(
        public=public,
        canonical_solution="private",
        upstream_test="def check(candidate): pass",
        upstream_difficulty="fixture",
    )


def setup_for(model, tasks, cap, **options):
    model = model.model_copy(
        update={
            "settings": (
                Setting(
                    name="num_predict",
                    value=cap,
                    support="documented",
                    evidence="Ollama API reference",
                ),
                *model.settings,
            )
        }
    )
    return build_setup("budget-" + str(cap), model, tasks, IMAGE, protocol_version="3.3", **options)


def test_plan_requires_cap_only_and_checks_cross_suite_family_overlap(model, task):
    tasks = (private(task),)
    left, right = (setup_for(model, tasks, cap) for cap in (64, 128))
    planned = make_budget_ladder(((left, tasks), (right, tasks)), max_limit_finishes=0)
    assert [condition.cap for condition in planned.conditions] == [64, 128]
    assert planned.setting == "num_predict"
    assert planned.families == ("qhe/0",)
    with pytest.raises(StateError, match="increasing"):
        make_budget_ladder(((right, tasks), (left, tasks)), max_limit_finishes=0)

    changed = setup_for(model, tasks, 128, system_prompt="Explain more")
    with pytest.raises(StateError, match="only the output cap"):
        make_budget_ladder(((left, tasks), (changed, tasks)), max_limit_finishes=0)
    changed = right.model_copy(update={"http_timeout": 12.0})
    with pytest.raises(StateError, match="only the output cap"):
        make_budget_ladder(((left, tasks), (changed, tasks)), max_limit_finishes=0)

    alternate_suite = task.model_copy(
        update={
            "suite": "normal",
            "prompt_format": "function_completion",
            "prompt": 'def answer(x):\n    """Return x plus one."""\n',
        }
    )
    target_tasks = (private(alternate_suite),)
    target = setup_for(model, target_tasks, 128)
    with pytest.raises(StateError, match="overlap.*qhe/0"):
        make_budget_ladder(
            ((left, tasks), (right, tasks)), max_limit_finishes=0, target=(target, target_tasks)
        )
    other = task.model_copy(update={"task_id": "qiskitHumanEval/1", "family_id": "qhe/1"})
    target_tasks = (private(other),)
    target = setup_for(model, target_tasks, 128)
    with_target = make_budget_ladder(
        ((left, tasks), (right, tasks)), max_limit_finishes=0, target=(target, target_tasks)
    )
    assert with_target.target_setup_digest == target.digest
    assert with_target.target_families == ("qhe/1",)


@pytest.mark.parametrize(
    "adapter_name,reason,details,text,expected",
    [
        ("openai-chat", "length", {}, "", "reported_limit"),
        ("openai-chat", "stop", {"refusal": "declined"}, "", "other_finish"),
        ("openai-chat", "stop", {}, "answer", "ordinary_stop"),
        (
            "openai-responses",
            "incomplete",
            {"incomplete_details": {"reason": "max_output_tokens"}},
            "",
            "reported_limit",
        ),
        (
            "openai-responses",
            "incomplete",
            {"incomplete_details": {"reason": "content_filter"}},
            "",
            "other_finish",
        ),
        ("openai-responses", "incomplete", {}, "answer", "unknown_finish"),
        (
            "openai-responses",
            "incomplete",
            {"incomplete_details": {"reason": "completed"}},
            "answer",
            "unknown_finish",
        ),
        ("gemini", "MAX_TOKENS", {}, "", "reported_limit"),
        ("gemini", "prompt_blocked", {}, "", "other_finish"),
        ("gemini", "STOP", {}, "answer", "ordinary_stop"),
        ("gemini", "STOP", {"promptFeedback": {"blockReason": "SAFETY"}}, "answer", "other_finish"),
        ("ollama", "length", {}, "", "reported_limit"),
        ("ollama", "stop", {"tool_calls": [{}]}, "answer", "other_finish"),
        ("ollama", "stop", {}, "  ", "other_finish"),
        ("ollama", None, {}, "answer", "unknown_finish"),
    ],
)
def test_finish_mapping_preserves_semantic_distinctions(
    adapter_name, reason, details, text, expected
):
    generation = Generation(
        text=text,
        returned_model="fixture",
        response_id=None,
        finish_reason=reason,
        usage={},
        metadata=details,
    )
    assert classify_finish(adapter_name, generation, {})["finish_class"] == expected


def test_reported_limit_and_tool_output_are_recorded_independently():
    response = {
        "model": "example",
        "status": "incomplete",
        "incomplete_details": {"reason": "max_output_tokens"},
        "output": [{"type": "function_call"}],
    }
    generation = adapter("openai-responses").parse(response)
    assert classify_finish("openai-responses", generation, response) == {
        "finish_class": "reported_limit",
        "finish_detail": "max_output_tokens",
        "non_answer_signal": True,
    }


@dataclass
class Captured:
    ledger: object
    run_id: str
    calls: list


def capture(
    ledger, setup, tasks, *, finish, discovered="1", http_error=False, skip=False, host=True
):
    model = setup.protocol.model
    context = execution_context(setup) if host else {"setup": setup.model_dump(mode="json")}
    run = ledger.create_run(setup.protocol, context)
    provider = adapter(model.adapter)
    requests = {
        f"{task.public.suite}/{task.public.task_id}": provider.prepare(model, task.public, None)
        for task in tasks
    }
    calls = []
    fixtures = {
        "/api/version": {"version": "fixture"},
        "/api/tags": {"models": [{"name": model.model, "digest": discovered * 64}]},
        "/api/show": {"model_info": {"architecture": "fixture"}},
        "/api/ps": {"models": []},
    }

    def handle(request):
        calls.append(request.url.path)
        if request.url.path in fixtures:
            return httpx.Response(200, json=fixtures[request.url.path])
        assert request.url.path == "/api/chat"
        if http_error:
            return httpx.Response(503, json={"error": "deliberate"})
        return httpx.Response(
            200,
            json={
                "model": model.model,
                "done": True,
                "done_reason": finish,
                "message": {"role": "assistant", "content": "    return x+1"},
                "prompt_eval_count": 12,
                "eval_count": 8,
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        runner = GenerationRunner(ledger, run, requests, Transport(model, client))
        if not skip:
            runner.step()
    return Captured(ledger, run, calls)


@pytest.mark.parametrize(
    "finish,discovered,error,skip,host,reason",
    [
        ("stop", "1", False, False, True, None),
        ("stop", "2", False, False, True, "model_discovery_changed"),
        (None, "1", False, False, True, "unclassified_finishes"),
        ("stop", "1", True, False, True, "unreturned_samples"),
        ("stop", "1", False, True, True, "unreturned_samples"),
        ("stop", "1", False, False, False, "host_context_unbound"),
    ],
)
def test_report_is_bound_to_each_sample_and_never_excludes_missing(
    ledger, model, task, finish, discovered, error, skip, host, reason
):
    tasks = (private(task),)
    left, right = (setup_for(model, tasks, cap) for cap in (64, 128))
    plan = make_budget_ladder(((left, tasks), (right, tasks)), max_limit_finishes=0)
    first = capture(ledger, left, tasks, finish="length")
    second = capture(
        ledger,
        right,
        tasks,
        finish=finish,
        discovered=discovered,
        http_error=error,
        skip=skip,
        host=host,
    )
    matches = ((left, tasks, ledger, first.run_id), (right, tasks, ledger, second.run_id))
    report = report_budget_ladder(plan, matches)
    ledger.create_run(right.protocol, execution_context(right))
    assert canonical(report) == canonical(report_budget_ladder(plan, matches))
    assert report["publication_eligible"] is False
    assert report["stages"][0]["finish_counts"]["reported_limit"] == 1
    assert report["stages"][0]["slots"][0]["reported_usage"]["eval_count"] == 8
    assert "return x" not in str(report)
    if reason is None:
        assert report["lowest_tested_cap_meeting_rule"] == 128
        assert report["status"] == "observed_diagnostic"
    else:
        assert report["lowest_tested_cap_meeting_rule"] is None
        assert report["status"] == "inconclusive"
        assert reason in report["comparison_blockers"] + report["stages"][1]["blockers"]
    assert len(report["stages"][1]["slots"]) == 1
    assert report["stages"][1]["planned_samples"] == 1
    assert first.calls.count("/api/chat") == 1
    assert second.calls.count("/api/chat") == (0 if skip else 1)


def test_report_replays_discovery_identity_from_captured_bytes(ledger, model, task):
    tasks = (private(task),)
    left, right = (setup_for(model, tasks, cap) for cap in (64, 128))
    plan = make_budget_ladder(((left, tasks), (right, tasks)), max_limit_finishes=0)
    first = capture(ledger, left, tasks, finish="length")
    second = capture(ledger, right, tasks, finish="stop")
    record = ledger.blob(
        ledger.db.execute(
            "SELECT content FROM model_observations WHERE run_id=? ORDER BY id LIMIT 1",
            (second.run_id,),
        ).fetchone()["content"]
    )
    record["identity"] = {"status": "unavailable", "reason": "inconsistent fixture identity"}
    ledger.record_model_observation(second.run_id, record)
    with pytest.raises(StateError, match="identity differs from captured observations"):
        report_budget_ladder(
            plan, ((left, tasks, ledger, first.run_id), (right, tasks, ledger, second.run_id))
        )


def test_report_rejects_inconsistent_returned_wire_evidence(ledger, model, task, monkeypatch):
    tasks = (private(task),)
    left, right = (setup_for(model, tasks, cap) for cap in (64, 128))
    plan = make_budget_ladder(((left, tasks), (right, tasks)), max_limit_finishes=0)
    first = capture(ledger, left, tasks, finish="length")
    generate = Transport.generate

    def inconsistent_capture(self, request, provider):
        delivery = generate(self, request, provider)
        return replace(
            delivery,
            evidence={
                **delivery.evidence,
                "response_capture_version": "encoded_entity_v2",
                "wire_sha256": "0" * 64,
                "wire_bytes": 1,
            },
        )

    monkeypatch.setattr(Transport, "generate", inconsistent_capture)
    second = capture(ledger, right, tasks, finish="stop")
    with pytest.raises(StateError, match="Could not replay the returned provider response"):
        report_budget_ladder(
            plan, ((left, tasks, ledger, first.run_id), (right, tasks, ledger, second.run_id))
        )
