"""Public value revisions of the pinned one-qubit dataset tasks."""

from graybench.contracts import PublicTask
from graybench.datasets import JudgeTask
from graybench.one_qubit_values import (
    ENTROPY_EPSILON,
    ENTROPY_ORACLE,
    FIDELITY_ORACLE,
    PURITY_ORACLE,
    QUBIT_DATASET,
    QUBIT_TASK_KEYS,
    one_qubit_calls,
)
from graybench.protected_semantic_judge import ProtectedSemanticTask, SemanticCase
from graybench.protected_value_contract import ProtectedValueContract

SOURCE_DIGESTS = {
    ENTROPY_ORACLE: {
        "normal": "be21b640694fe380d397454386ceb4cf283614dc48154d0e68b006a0cb22f470",
        "hard": "1d3d04df6fe42bdab336d3e4d6640056ed4c21d7bb9e7d4e2ffb842189e368c0",
    },
    PURITY_ORACLE: {
        "normal": "47aac9f1b72f36d2cad0d4f638d9f59d577b6f0f5066a229099d9e15e8a82ffa",
        "hard": "017bf0641cbad2f924d226b33f634ed6474a44020ff037d816cb2c884db1d7b2",
    },
    FIDELITY_ORACLE: {
        "normal": "510a01c027c49c979d47061f57011cf6e237250605d0edacfb09a7d3cb921197",
        "hard": "280b7f6198b39b1a65961f258ca2f2f08c8a27bbb332e1827a72ceba03d4a873",
    },
}
WIRE = (
    "Return arrays of values. Python lists and tuples are scored as arrays. Each complex "
    "number is a [real, imaginary] pair of finite int or float components in [-2, 2]. "
    "Booleans are invalid. Repeated records and any construction method are allowed. "
)
DENSITY = (
    "Return exactly ten one-qubit density matrices, each as two rows of two complex numbers "
    "in computational basis order. Diagonal imaginary parts and differences between "
    "off-diagonal conjugates are at most 1e-12 per component. The real trace differs "
    "from one by at most 1e-12. The judge symmetrizes "
    "and divides by the real trace. The resulting minimum eigenvalue is at least -1e-12. "
    "For evaluating the metric the judge clips tolerated negative eigenvalues to zero "
    "and renormalizes the spectrum. "
)
REQUIREMENTS = {
    ENTROPY_ORACLE: (
        DENSITY + "The input epsilon is a finite real value from 1e-12 through 1 bit. "
        "Every matrix has von Neumann entropy in bits strictly below epsilon. "
        "The judge bounds entropy with decimal arithmetic, increasing precision near the "
        "threshold. An unresolved comparison is recorded as an evaluation error."
    ),
    PURITY_ORACLE: DENSITY + "The purity, the sum of squared eigenvalues, is strictly above 1/2.",
    FIDELITY_ORACLE: (
        "Return exactly ten pairs of one-qubit statevectors. Each pair holds two "
        "arrays, each containing the two complex amplitudes in computational basis order. "
        "Each squared norm differs from one by at most 1e-12. The squared magnitude "
        "of the normalized inner product is strictly above 9/10."
    ),
}


def qubit_dataset_task(source: JudgeTask) -> ProtectedSemanticTask:
    suite = source.public.suite
    oracle = next(
        (key for key, task in QUBIT_TASK_KEYS.items() if task == source.public.task_id), None
    )
    if oracle is None or source.digest != SOURCE_DIGESTS[oracle].get(suite):
        raise ValueError("Expected exact pinned QHE one-qubit dataset source")
    entry = source.public.entry_point
    signature = entry + ("(epsilon)" if oracle == ENTROPY_ORACLE else "()")
    requirement = WIRE + REQUIREMENTS[oracle]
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
        positional=(ENTROPY_EPSILON,) if oracle == ENTROPY_ORACLE else (),
        result=QUBIT_DATASET,
    )
    return ProtectedSemanticTask(
        contract=contract,
        oracle=oracle,
        cases=tuple(SemanticCase(case_id=key, call=call) for key, call in one_qubit_calls(oracle)),
    )
