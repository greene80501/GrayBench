"""Offline intake and reproducible overlap screening for private holdout tasks."""

import ast
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, TypeAdapter, model_validator

from graybench.binary_comparison import load_binary_json
from graybench.bundle_signature import read_regular_file
from graybench.contracts import Contract, PublicTask
from graybench.datasets import JudgeTask, load_suite
from graybench.identity import canonical, identity
from graybench.ledger import StateError
from graybench.provenance import source_manifest
from graybench.qhe_population import PINS

FILE_LIMIT = 64 * 1024**2
PROMPT_SHINGLE_SIZE = 3
PROMPT_THRESHOLD = 75
PYTHON_SHINGLE_SIZE = 5
PYTHON_THRESHOLD = 85
PROMPT_FORMATS = {"normal": "function_completion", "hard": "standalone_function"}
FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef)
DOCSTRING_NODES = (ast.Module, ast.ClassDef, *FUNCTION_NODES)
DeclaredText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _label(text):
    return unicodedata.normalize("NFKC", text).casefold().strip()


class HoldoutFamily(Contract):
    author: DeclaredText
    authored_on: date
    license: DeclaredText
    authorship_evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    tasks: tuple[JudgeTask, JudgeTask]

    @model_validator(mode="after")
    def paired_variants(self):
        a, b = (task.public for task in self.tasks)
        if (
            {a.suite, b.suite} != set(PROMPT_FORMATS)
            or any(item.prompt_format != PROMPT_FORMATS[item.suite] for item in (a, b))
            or (a.family_id, a.task_id, a.entry_point) != (b.family_id, b.task_id, b.entry_point)
            or not _label(a.family_id)
            or not _label(a.task_id)
        ):
            raise ValueError("Each family needs matching Normal and Hard task identities")
        return self


class HoldoutSplit(Contract):
    schema_version: Literal["1"]
    version: DeclaredText
    families: tuple[HoldoutFamily, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_families(self):
        first = [family.tasks[0].public for family in self.families]
        if any(
            len({_label(getattr(task, field)) for task in first}) != len(first)
            for field in ("family_id", "task_id")
        ):
            raise ValueError("Holdout families and task identities must be distinct")
        return self


DEVELOPMENT_TASKS = TypeAdapter(Annotated[tuple[JudgeTask | PublicTask, ...], Field(min_length=1)])


def _read_private(path, schema, label):
    raw = read_regular_file(path, limit=FILE_LIMIT, label=label)
    try:
        # Reject duplicate keys before Pydantic applies the strict JSON contract.
        value = schema.validate_json(canonical(load_binary_json(raw)))
    except (ValueError, StateError, RecursionError):
        # Validation details can include private source code and expected values.
        raise ValueError(f"{label} violates its JSON schema") from None
    return value, sha256(raw).hexdigest()


def _shingles(tokens, size):
    return frozenset(tuple(tokens[i : i + size]) for i in range(len(tokens) - size + 1))


def _similar(left, right, threshold):
    return bool(left and right and 100 * len(left & right) >= threshold * len(left | right))


def _description(public):
    if public.prompt_format == "standalone_function":
        return public.prompt.split("\nYou must implement this using a function named", 1)[0]
    try:
        tree = ast.parse(public.prompt)
    except (ValueError, SyntaxError, RecursionError):
        # A function-completion prompt may end at the signature.
        return public.prompt
    for node in tree.body:
        if isinstance(node, FUNCTION_NODES) and node.name == public.entry_point:
            return ast.get_docstring(node) or public.prompt
    return public.prompt


def _structure(node):
    yield type(node).__name__
    if isinstance(node, ast.Attribute):
        yield node.attr
    elif isinstance(node, ast.Constant):
        yield type(node.value).__name__
    elif isinstance(node, ast.alias):
        yield node.name
    elif isinstance(node, ast.keyword):
        yield node.arg or ""
    for child in ast.iter_child_nodes(node):
        yield from _structure(child)
    yield ")"


@dataclass(frozen=True)
class _TaskScan:
    public: PublicTask
    prompt_words: tuple[str, ...]
    prompt_shingles: frozenset[tuple[str, ...]]
    python_digest: str | None
    structure: tuple[str, ...]
    python_shingles: frozenset[tuple[str, ...]]

    @property
    def key(self):
        return f"{self.public.suite}/{self.public.task_id}"


def _reference_fingerprint(task):
    public = task.public
    code = task.canonical_solution
    if public.prompt_format == "function_completion":
        code = public.prompt + code
    try:
        tree = ast.parse(code)
        ast.parse(task.upstream_test)
        if (
            sum(
                isinstance(node, FUNCTION_NODES) and node.name == public.entry_point
                for node in tree.body
            )
            != 1
        ):
            raise ValueError("Expected a single canonical entry point")
        for node in ast.walk(tree):
            if isinstance(node, DOCSTRING_NODES) and ast.get_docstring(node) is not None:
                del node.body[0]
        structure = tuple(_structure(tree))
        python_digest = identity(ast.dump(tree, include_attributes=False))
    except (ValueError, SyntaxError, RecursionError):
        raise ValueError("A holdout or development record has invalid task Python") from None
    return python_digest, structure


def _scan(task):
    if isinstance(task, JudgeTask):
        public = task.public
        python_digest, structure = _reference_fingerprint(task)
    else:
        public = task
        python_digest, structure = None, ()
    words = tuple(re.findall(r"\w+", _label(_description(public))))
    return _TaskScan(
        public,
        words,
        _shingles(words, PROMPT_SHINGLE_SIZE),
        python_digest,
        structure,
        _shingles(structure, PYTHON_SHINGLE_SIZE),
    )


def _reasons(left, right):
    reasons = []
    if _label(left.public.family_id) == _label(right.public.family_id):
        reasons.append("same_family")
    if _label(left.public.task_id) == _label(right.public.task_id):
        reasons.append("same_task_id")
    if left.prompt_words and left.prompt_words == right.prompt_words:
        reasons.append("same_prompt")
    elif _similar(left.prompt_shingles, right.prompt_shingles, PROMPT_THRESHOLD):
        reasons.append("similar_prompt")
    if left.python_digest is not None and left.python_digest == right.python_digest:
        reasons.append("same_canonical_python")
    elif left.structure and left.structure == right.structure:
        reasons.append("same_python_structure")
    elif _similar(left.python_shingles, right.python_shingles, PYTHON_THRESHOLD):
        reasons.append("similar_python_structure")
    return reasons


def _build_screen(split_path: Path, cache: Path, development):
    split, split_digest = _read_private(split_path, TypeAdapter(HoldoutSplit), "Holdout split")
    pinned = load_suite("normal", cache) + load_suite("hard", cache)
    corpora = {"pinned-qiskit-humaneval": pinned}
    sources = {
        "pinned-qiskit-humaneval": {
            "pins": PINS,
            "task_records": len(pinned),
            "python_reference_records": len(pinned),
            "dataset_digest": identity([task.digest for task in pinned]),
        }
    }
    for index, path in enumerate(development, 1):
        name = f"development/{index}"
        tasks, digest = _read_private(path, DEVELOPMENT_TASKS, "Development corpus")
        corpora[name] = tasks
        sources[name] = {
            "task_records": len(tasks),
            "python_reference_records": sum(isinstance(task, JudgeTask) for task in tasks),
            "sha256": digest,
        }
    comparison = {name: tuple(map(_scan, tasks)) for name, tasks in corpora.items()}
    holdout = sorted(
        (_scan(task) for family in split.families for task in family.tasks),
        key=lambda item: item.key,
    )
    flagged = []
    for index, item in enumerate(holdout):
        earlier_families = (
            other for other in holdout[:index] if other.public.family_id != item.public.family_id
        )
        for name, others in (*comparison.items(), ("holdout", earlier_families)):
            for other in others:
                reasons = _reasons(item, other)
                if reasons:
                    flagged.append(
                        {
                            "holdout_task": item.key,
                            "comparison_corpus": name,
                            "comparison_task": other.key,
                            "reasons": reasons,
                        }
                    )
    report = {
        "schema": "graybench_holdout_screen_v1",
        "engine_source_digest": source_manifest()["digest"],
        "holdout_version": split.version,
        "holdout_sha256": split_digest,
        "families": len(split.families),
        "development_corpora": sources,
        "similarity": {
            "prompt_ngram": PROMPT_SHINGLE_SIZE,
            "prompt_jaccard_percent": PROMPT_THRESHOLD,
            "python_ngram": PYTHON_SHINGLE_SIZE,
            "python_jaccard_percent": PYTHON_THRESHOLD,
        },
        "flagged_pairs": flagged,
        "independent_review": "pending",
        "publication_eligible": False,
    }
    return split, report


def replay_holdout_screen(split_path: Path, cache: Path, report_path: Path, *, development=()):
    split, report = _build_screen(split_path, cache, development)
    raw = canonical(report)
    saved = read_regular_file(report_path, limit=len(raw), label="Private holdout report")
    if raw != saved:
        raise ValueError("Private holdout report differs from replay")
    return split, report, raw


def screen_holdout(split_path: Path, cache: Path, output: Path, *, development=(), check=False):
    if check:
        _, report, raw = replay_holdout_screen(split_path, cache, output, development=development)
    else:
        _, report = _build_screen(split_path, cache, development)
        raw = canonical(report)
        with output.open("xb") as stream:
            stream.write(raw)
    return {
        "verified": check,
        "holdout_sha256": report["holdout_sha256"],
        "report_sha256": sha256(raw).hexdigest(),
        "families": report["families"],
        "flagged_pairs": len(report["flagged_pairs"]),
        "publication_eligible": False,
    }
