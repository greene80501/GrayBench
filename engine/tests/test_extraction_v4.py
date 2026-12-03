import ast
import os
import warnings
from pathlib import Path

import pytest
from test_extraction import normal

from graybench.campaign_setup import CampaignSetup, build_setup
from graybench.datasets import load_suite
from graybench.extraction import extract
from graybench.identity import canonical

V4 = "unique_entrypoint_fence_v4"
V3 = "unique_entrypoint_fence_v3"


@pytest.mark.parametrize("fenced", [False, True])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_v4_joins_authored_indented_body_on_its_own_line(fenced, newline):
    task = normal().model_copy(update={"prompt": normal().prompt.rstrip("\n")})
    suffix = f"    return sqrt(x){newline}"
    response = f"  ```python{newline}  {suffix}  ```" if fenced else suffix
    old = extract(response, task, V3)
    assert old.code == task.prompt + suffix
    with pytest.raises(SyntaxError):
        ast.parse(old.code)
    result = extract(response, task, V4)
    assert result.error is None
    assert not result.public_prefix
    assert result.code == task.prompt + "\n" + suffix
    assert result.method == ("single_fence" if fenced else "raw") + "+prompt+newline"
    compiled = compile(result.code, "<authored-answer>", "exec")
    namespace = {}
    exec(compiled, namespace)
    assert namespace["answer"](81) == 9


@pytest.mark.parametrize(
    "suffix",
    [
        "\n    return sqrt(x)\n",
        "\r\n    return sqrt(x)\r\n",
        "    ; return sqrt(x)\n",
        "    # written comment\n    return sqrt(x)\n",
        "    return (\n",
        "    continue\n",
        "return sqrt(x)\n",
        "def answer(x): return sqrt(x)\n",
        "    return '\ud800'\n",
    ],
)
def test_v4_preserves_other_body_and_full_function_handling(suffix):
    task = normal().model_copy(update={"prompt": normal().prompt.rstrip("\n")})
    assert extract(suffix, task, V4) == extract(suffix, task, V3)


def test_v4_keeps_full_fence_selection_and_hard_suite_handling(task):
    response = "  ```python\n  def answer(x): return sqrt(x)\n  ```\n```bash\npython demo.py\n```"
    expected = "def answer(x): return sqrt(x)\n"
    result = extract(response, task, V4)
    assert result.code == expected
    assert result.method == V4
    assert not result.public_prefix
    ambiguity = response + "\n```python\ndef answer(x): return x\n```"
    assert extract(ambiguity, task, V4).error
    assert extract("    return sqrt(x)\n", task, V4) == extract("    return sqrt(x)\n", task, V3)


def test_v4_keeps_existing_prompt_newline_and_exact_reproduction():
    task = normal()
    suffix = "    return sqrt(x)\n"
    assert extract(suffix, task, V4) == extract(suffix, task, V3)
    missing_boundary = task.model_copy(update={"prompt": task.prompt.rstrip("\n")})
    assert extract(suffix, missing_boundary, "exact_prompt_suffix_v1").error
    exact = extract("\n" + suffix, missing_boundary, "exact_prompt_suffix_v1")
    assert exact.code == missing_boundary.prompt + "\n" + suffix
    assert exact.method == "exact_prompt_suffix_v1"


def test_v4_never_executes_the_candidate_when_checking_the_boundary():
    task = normal().model_copy(update={"prompt": normal().prompt.rstrip("\n")})
    result = extract("    raise RuntimeError('candidate logic')\n", task, V4)
    assert result.error is None
    assert result.method == "raw+prompt+newline"


def test_v4_boundary_selection_uses_syntax_not_ambient_warning_filters():
    task = normal().model_copy(update={"prompt": normal().prompt.rstrip("\n")})
    suffix = r"    return '\q'" + "\n"
    with warnings.catch_warnings():
        warnings.simplefilter("error", SyntaxWarning)
        result = extract(suffix, task, V4)
    assert result.code == task.prompt + "\n" + suffix
    assert result.method == "raw+prompt+newline"


@pytest.mark.skipif(not os.environ.get("GRAYBENCH_TEST_CACHE"), reason="Pinned cache required")
@pytest.mark.parametrize("fenced", [False, True])
def test_v4_recovers_pinned_normal_suffixes_without_changing_python_ast(fenced):
    cache = Path(os.environ["GRAYBENCH_TEST_CACHE"])
    suite = load_suite("normal", cache)
    inserted = 0
    method = ("single_fence" if fenced else "raw") + "+prompt+newline"
    for source in suite:
        assert source.canonical_solution.startswith("\n")
        suffix = source.canonical_solution[1:]
        if fenced and not suffix.endswith("\n"):
            suffix += "\n"
        response = f"```python\n{suffix}```" if fenced else suffix
        result = extract(response, source.public, V4)
        expected = source.public.prompt + "\n" + suffix
        assert result.error is None, source.public.task_id
        assert ast.dump(ast.parse(result.code)) == ast.dump(ast.parse(expected)), (
            source.public.task_id
        )
        if result.method == method:
            inserted += 1
            assert result.code == expected
    assert inserted == 150


@pytest.mark.skipif(not os.environ.get("GRAYBENCH_TEST_CACHE"), reason="Pinned cache required")
def test_v4_is_bound_to_the_campaign_and_judge_policy(model):
    cache = Path(os.environ["GRAYBENCH_TEST_CACHE"])
    suite = load_suite("normal", cache)
    setup = build_setup(
        "Chat completion boundary", model, (suite[4],), "sha256:" + "c" * 64, extraction=V4
    )
    restored = CampaignSetup.model_validate_json(canonical(setup.model_dump(mode="json")))
    (task,) = restored.tasks(cache)
    _, manifest = restored.judge().configuration(task)
    assert manifest["extraction_policy"] == restored.protocol.extraction == V4
    old = build_setup(
        "Chat completion boundary", model, (suite[4],), "sha256:" + "c" * 64, extraction=V3
    )
    _, old_manifest = old.judge().configuration(task)
    assert old_manifest["extraction_policy"] == V3
    assert manifest != old_manifest
    assert restored.protocol.request_digests == old.protocol.request_digests
    assert restored.protocol.digest != old.protocol.digest
