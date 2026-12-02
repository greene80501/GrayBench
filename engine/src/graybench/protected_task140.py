"""Development-only probability-vector contract derived from pinned QHE Task 140."""

from graybench.contracts import PublicTask
from graybench.datasets import JudgeTask
from graybench.probability_values import (
    TASK140_ORACLE,
    TASK140_THRESHOLDS,
    THRESHOLD_SHAPE,
    VECTORS_SHAPE,
)
from graybench.probability_values_v2 import TASK140_ORACLE_V2
from graybench.protected_semantic_judge import ProtectedSemanticTask, SemanticCase
from graybench.protected_value_contract import ProtectedValueContract, ValueCall

SOURCE_DIGESTS = {
    "normal": "ceac6337eeff3fe794c61f21e2632b7159f9448eae5f20677b8d0c9c875693c2",
    "hard": "dce7b69543ef37e11a7b2b9ac5a5c1522840ec22d283e6356344df8456b66ee7",
}
REQUIREMENT = (
    "Given a finite real threshold epsilon in [0, 4) bits, return exactly ten probability "
    "vectors as nested arrays. Python lists and tuples are scored as arrays of values. "
    "Each vector contains 16 finite int or float values in [0, 1], with an absolute "
    "difference of at most 1e-12 between its sum and 1. "
    "For each vector, Shannon entropy in bits must be strictly greater than epsilon. "
    "The judge uses math.fsum for the mass, divides entries by that mass after validating "
    "it, then sums -p*log2(p) with math.fsum over positive normalized entries. Zero "
    "entries contribute zero. Booleans are invalid. Repeated vectors and any "
    "construction method are allowed."
)
REQUIREMENT_V2 = (
    "Given a finite real threshold epsilon in [0, 4) bits, return exactly ten probability "
    "vectors as nested arrays. Python lists and tuples are scored as arrays of values. "
    "Each vector contains 16 finite int or float values in [0, 1], with an absolute "
    "difference of at most 1e-12 between its sum and 1. Booleans are invalid. "
    "For each vector, Shannon entropy in bits must be strictly greater than epsilon. "
    "The judge checks the exact mass of the decoded numbers and divides by that mass. "
    "Zero entries contribute zero. The judge decides the entropy comparison exactly "
    "for probabilities that are reciprocal powers of two and uses outward decimal bounds "
    "otherwise. An unresolved comparison is recorded as an evaluation error. "
    "Repeated vectors and any construction method are allowed."
)


def task140_value_task(source: JudgeTask) -> ProtectedSemanticTask:
    return _task140_value_task(source, TASK140_ORACLE, REQUIREMENT)


def task140_value_task_v2(source: JudgeTask) -> ProtectedSemanticTask:
    return _task140_value_task(source, TASK140_ORACLE_V2, REQUIREMENT_V2)


def _task140_value_task(source, oracle, requirement):
    suite = source.public.suite
    if source.public.task_id != "qiskitHumanEval/140" or source.digest != SOURCE_DIGESTS.get(suite):
        raise ValueError("Expected the exact pinned QHE task-140 source")
    signature = "shannon_entropy_data(epsilon)"
    prompt = (
        f'def {signature}:\n    """{requirement}"""\n'
        if suite == "normal"
        else requirement + f" Implement `{signature}` in Python."
    )
    contract = ProtectedValueContract(
        source_task_digest=source.digest,
        public=PublicTask(
            suite=suite,
            task_id=source.public.task_id,
            family_id=source.public.family_id,
            prompt=prompt,
            entry_point=source.public.entry_point,
            prompt_format=source.public.prompt_format,
        ),
        positional=(THRESHOLD_SHAPE,),
        result=VECTORS_SHAPE,
    )
    return ProtectedSemanticTask(
        contract=contract,
        oracle=oracle,
        cases=tuple(
            SemanticCase(case_id=f"threshold-{threshold}", call=ValueCall(args=(threshold,)))
            for threshold in TASK140_THRESHOLDS
        ),
    )
