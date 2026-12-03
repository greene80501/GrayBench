"""Public, pinned value contracts for the two-qubit density dataset conditions."""

from graybench.contracts import PublicTask
from graybench.datasets import JudgeTask
from graybench.protected_semantic_judge import ProtectedSemanticTask, SemanticCase
from graybench.protected_value_contract import ProtectedValueContract
from graybench.two_qubit_values import (
    CONCURRENCE_ORACLE,
    DENSITY_DATASET,
    EOF_ORACLE,
    EPSILON_SHAPES,
    MI_ORACLE,
    TEN_DENSITIES,
    TWO_QUBIT_TASK_KEYS,
    two_qubit_calls,
)

SOURCE_DIGESTS = {
    EOF_ORACLE: {
        "normal": "2be3079df3b7cedb1cdcf70b6a309dae101ab20b6068b275904c2abeb1cc8bf0",
        "hard": "66800733fd2f48f077d41aa36722b47493c5880a489ba95438242900b7930914",
    },
    MI_ORACLE: {
        "normal": "de351c035f26e2f43f7becf57f4bdc75e68811b66290e7428c4b5a5ea53e02af",
        "hard": "bf21119abb70c50409fb31b82f75e2011fe72d677231e1877a60e0199811fafa",
    },
    CONCURRENCE_ORACLE: {
        "normal": "ae6b95624c7acc6b946de5b8ce387aa553de1737e0345993fd39d7c5793cd2c5",
        "hard": "77914a47ed2bc8dfcc1715b70bd23334cf81255d2c46f9a96791b2462cd7a106",
    },
}
_DENSITY = (
    "Return two-qubit density matrices as four rows of four complex numbers in "
    "computational basis order 00, 01, 10, 11. Each complex number is a [real, "
    "imaginary] pair of finite int or float components in [-2, 2]. Python lists "
    "and tuples are scored as arrays. Booleans are invalid. The real trace, "
    "diagonal imaginary parts and off-diagonal conjugacy are checked with "
    "absolute tolerance 1e-12 per applicable component. After symmetrizing and "
    "dividing by the real trace, the minimum eigenvalue must be at least -1e-12. "
    "For metric evaluation the judge clips tolerated negative eigenvalues to "
    "zero and renormalizes. Repeated matrices and any construction method are "
    "allowed. The score uses the trusted metric rounded to six decimal places "
    "with ties to even. The threshold uses the decimal spelling of its Python "
    "numeric value. When the other checks leave the verdict open, a numerical "
    "guard crossing the rounded decision leaves the judgment unscored. "
)
_REQUIREMENTS = {
    EOF_ORACLE: (
        "Return one to 32 matrices. The input epsilon is finite and in [0, 1] bits. "
        "Each matrix's rounded entanglement of formation must be at least epsilon. "
        "The comparison guard is 2e-7 bits."
    ),
    MI_ORACLE: (
        "Return one to 32 matrices. The input epsilon is finite and in [0, 2) bits. "
        "Each matrix's rounded quantum mutual information between its two qubits must "
        "be strictly greater than epsilon. The comparison guard is 1e-10 bits."
    ),
    CONCURRENCE_ORACLE: (
        "Return exactly ten matrices. Each matrix's rounded concurrence must be zero. "
        "The comparison guard for concurrence is 2e-7."
    ),
}


def two_qubit_dataset_task(source: JudgeTask) -> ProtectedSemanticTask:
    oracle = next(
        (key for key, task in TWO_QUBIT_TASK_KEYS.items() if task == source.public.task_id), None
    )
    suite = source.public.suite
    if oracle is None or source.digest != SOURCE_DIGESTS[oracle].get(suite):
        raise ValueError("Expected exact pinned QHE two-qubit dataset source")
    entry = source.public.entry_point
    signature = entry + ("(epsilon)" if oracle in EPSILON_SHAPES else "()")
    requirement = _DENSITY + _REQUIREMENTS[oracle]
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
            entry_point=entry,
            prompt_format=source.public.prompt_format,
        ),
        positional=(EPSILON_SHAPES[oracle],) if oracle in EPSILON_SHAPES else (),
        result=TEN_DENSITIES if oracle == CONCURRENCE_ORACLE else DENSITY_DATASET,
    )
    return ProtectedSemanticTask(
        contract=contract,
        oracle=oracle,
        cases=tuple(SemanticCase(case_id=key, call=call) for key, call in two_qubit_calls(oracle)),
    )
