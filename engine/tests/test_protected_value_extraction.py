import json
import subprocess
import sys

import pytest
from test_bloch_coverage_revisions import IMAGE
from test_bloch_coverage_revisions import pinned as pinned

from graybench import cli
from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.identity import canonical
from graybench.ledger import StateError
from graybench.mixed_task_conditions import RecipeCondition, ValueCondition, task_key
from graybench.protected_campaign import ProtectedCampaignSetup
from graybench.protected_oracle_review import run_protected_review
from graybench.protected_task_registry import VALUE_TASKS, revised_value_task
from graybench.protected_value_contract import FRESH_CASE_CONTAINERS, decode_value_response
from graybench.protected_value_runner import WORKER, ValueExecution

RAW = "raw_or_single_python_fence_v1"
CHAT = "unique_entrypoint_fence_v4"


def test_all_value_revisions_keep_their_existing_inputs_and_requests(pinned):
    _, tasks = pinned
    for source in tasks:
        if source.public.task_id not in VALUE_TASKS:
            continue
        baseline = revised_value_task(source)
        new = revised_value_task(source, oracle=baseline.oracle, extraction=CHAT)
        assert baseline == revised_value_task(source, extraction=RAW)
        assert new.contract.public == baseline.contract.public
        assert new.contract.extraction == CHAT
        assert new.cases == baseline.cases
        assert new.digest != baseline.digest
        assert new.contract.model_dump(exclude={"extraction"}) == baseline.contract.model_dump(
            exclude={"extraction"}
        )
        if source.public.suite == "hard":
            with pytest.raises(ValueError, match="function-completion"):
                revised_value_task(source, extraction="exact_prompt_suffix_v1")


def test_mixed_routes_freeze_the_same_extractor_without_changing_requests(pinned, model):
    cache, tasks = pinned
    value, graph = tasks[2], tasks[6]
    why = revised_value_task(value).oracle
    conditions = {
        task_key(value): ValueCondition(
            recipe="protected-value-v1", oracle=why, case_execution=FRESH_CASE_CONTAINERS
        ),
        task_key(graph): RecipeCondition(recipe="qhe6-basis-preparation-graph-v1"),
    }
    base = build_setup("same requests", model, (value, graph), IMAGE, task_conditions=conditions)
    setup = build_setup(
        "same requests", model, (value, graph), IMAGE, task_conditions=conditions, extraction=CHAT
    )
    restored = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    new_value, new_graph = restored.tasks(cache)
    old_value, _ = base.tasks(cache)
    judge = restored.judge()
    assert restored.protocol.request_digests == base.protocol.request_digests
    assert restored.protocol.judge_digest != base.protocol.judge_digest
    assert restored.protocol.dataset_digest != base.protocol.dataset_digest
    _, value_manifest = judge.configuration(new_value)
    _, graph_manifest = judge.configuration(new_graph)
    assert value_manifest["case_input_contract"]["extraction"] == CHAT
    assert value_manifest["runner"]["case_execution"] == FRESH_CASE_CONTAINERS
    assert graph_manifest["inner"]["extraction_policy"] == CHAT
    with pytest.raises(StateError, match="extraction"):
        judge.configuration(old_value)
    with pytest.raises(StateError, match="extraction"):
        judge.evaluate(old_value, "def bell_amplitudes(): return []")


def test_protected_oracle_review_freezes_the_selected_extractor(pinned, monkeypatch, tmp_path):
    cache, tasks = pinned
    source = tasks[2]
    captured = {}

    def freeze(sources, judge, output, *, probes_for, declared_judges):
        assert sources == (source,)
        assert probes_for(source)
        captured.update(declared_judges)

    monkeypatch.setattr("graybench.protected_oracle_review.run_review", freeze)
    monkeypatch.setattr(
        "graybench.protected_oracle_review.inspect_oracle_review", lambda *_: captured
    )
    manifests = run_protected_review(
        cache,
        tmp_path / "control.jsonl",
        suite=source.public.suite,
        image=IMAGE,
        task_ids=(source.public.task_id,),
        case_execution=FRESH_CASE_CONTAINERS,
        extraction=CHAT,
    )
    assert manifests[task_key(source)]["case_input_contract"]["extraction"] == CHAT


def test_protected_cli_freezes_v4_and_the_value_worker_consumes_its_selected_answer(
    pinned, model, monkeypatch, tmp_path, capsys
):
    cache, tasks = pinned
    source = tasks[2]
    suite = source.public.suite
    model_file = tmp_path / "model.json"
    output = tmp_path / "protected.json"
    ledger = tmp_path / "protected.sqlite"
    model_file.write_text(model.model_dump_json(), encoding="utf-8")

    def invoke(*args):
        monkeypatch.setattr(sys, "argv", ["graybench", *map(str, args)])
        cli.main()
        return json.loads(capsys.readouterr().out)

    invoke(
        "protected-plan",
        model_file,
        cache,
        output,
        "--suite",
        suite,
        "--task",
        task_key(source),
        "--image",
        IMAGE,
        "--name",
        "value fixture",
        "--label",
        "fixed tests",
        "--extraction",
        CHAT,
    )
    setup = ProtectedCampaignSetup.model_validate_json(output.read_bytes())
    assert setup.protocol.extraction == CHAT
    assert setup.validate_for_run(cache, setup.protocol)
    invoke("protected-create", output, cache, ledger)
    assert invoke("verify-ledger", ledger)["integrity"] == "verified"

    task = setup.tasks[0]
    answer = (
        "```python\ndef bell_amplitudes():\n    a = 2 ** -0.5\n"
        "    return [[a,0],[0,0],[0,0],[a,0]]\n```\n"
        "```bash\nprintf 'Example description'\n```"
    )
    judge = setup.judge()

    def invoke_authored_worker(contract, wire, count, evidence):
        # This bypasses Docker only for the authored test input above.
        assert contract.extraction == CHAT
        recorded = json.loads(wire)
        assert recorded["code"].startswith("def bell_amplitudes")
        with subprocess.Popen(
            [sys.executable, "-I", "-B", str(WORKER)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as worker:
            stdout, stderr = worker.communicate(wire, timeout=15)
            assert worker.returncode == 0, stderr
        return ValueExecution(
            "returned", decode_value_response(stdout, expected_count=count), evidence
        )

    monkeypatch.setattr(judge.runner, "_execute", invoke_authored_worker)
    assert judge.evaluate(task, source, answer).outcome == "pass"
    assert judge.evaluate(revised_value_task(source), source, answer).outcome == "candidate_error"
