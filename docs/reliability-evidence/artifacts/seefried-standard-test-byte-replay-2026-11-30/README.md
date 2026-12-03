# Claude Opus 4.6 Standard test-byte replay

This study tests whether the Standard test files explain disagreements between
the published Claude Opus 4.6 verdicts and GrayBench. It uses saved answers for
the 127 offline tasks whose public prompt and entry point are byte-identical
in the two corpora. All five samples per task are included. Sixteen other
offline tasks have different public inputs. Eight external-service tasks were
outside the original offline run. [Paper and reported scores](https://arxiv.org/html/2610.28678v1#S4.T2)

The two arms use the same extracted candidate code, public prefix,
entry point, exception policy, worker, and Docker image. One arm executes the
pinned upstream test and the other executes the test string from the paper's
released dataset. Each arm runs in a fresh container. The script alternates
the first arm across the frozen cases and runs four pairs concurrently. The
55 samples whose test strings are also identical provide a check for
variation under repeated execution. This is a test substitution in GrayBench's
environment. The authors' original evaluator environment is unavailable in
the released run configuration.

## Results

| Verdict source | Passing answers | Pass@1 | Disagreements with published labels |
| --- | ---: | ---: | ---: |
| Published labels on the same samples | 506 / 635 | 79.69% | |
| GrayBench with pinned upstream tests | 490 / 635 | 77.17% | 192 |
| GrayBench with released paper tests | 483 / 635 | 76.06% | 199 |

Seven binary verdicts changed between the replay arms. All seven changed
from agreement to disagreement with the published label. On task 71, the
released test requires three qubits where the pinned test requires two.
All five saved answers pass the pinned test and fail the released test.
The two changes on task 110 involve saved answers that call
`random_clifford`. The test source difference on that task is an assertion
message, so those changes cannot be attributed to a changed pass condition.

All 55 identical-test control pairs agree on exact outcome. Eleven still
disagree with the published labels. The fresh pinned arm changed two binary
verdicts compared with the earlier GrayBench replay of the same samples.
Both arms resolved all 635 answers under the pinned protocol. One pair
timed out in both arms. Removing it leaves the same seven changed verdicts
and 191 pinned-test versus 198 released-test disagreements across 634
answers.

The published labels still disagreed on 199 answers after the swap. The
127-task subset has a different denominator
from the paper's full score. The released verdicts and test strings do not
establish which evaluator, installed packages, or answer assembly produced
those results.

## Inputs and verification

Use the archived GrayBench engine at commit
`04baf639ed1d2ffed096b9abe859d8b99535bd98` with engine source digest
`f1098feb4199cb6dcfddd8eb593464e3366420106c571e283aa35c839828c697`.
The evaluator image is
`sha256:0d88e239fa099cd2b4977da5c09e2033a2b26e261f15fc205e748d1d36ece7ac`.
Use the Native Standard before-control bundle with manifest SHA-256
`2a348acfc00fcef88539645d639ec19af25f59ffff791073a1049e472ee78d22`
and its pinned dataset cache.

Supply these three files from the authors' release and the earlier GrayBench
Standard replay's `comparison-judgments.jsonl`. The script verifies every
input hash before planning or verifying the replay.

| Local file | Released file |
| --- | --- |
| `published-run.json` | [Recorded Standard verdicts](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/blob/1c4a349094524b15e99171fa57c10a05d09e3f71/data/results/claude-opus-4-6/qiskit_humaneval_standard/results_20260209_154603.json) |
| `published-problem-content.json` | [Saved Standard answers](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/blob/1c4a349094524b15e99171fa57c10a05d09e3f71/leaderboard/problem_content/QiskitHumanEval.json) |
| `published-dataset.json` | [Standard test dataset](https://github.com/QSCSoftwareEcosystem/quantum-leaderboard/blob/1c4a349094524b15e99171fa57c10a05d09e3f71/data/benchmarks/dataset_qiskit_test_human_eval_categorized.json) |

With the archived engine on `PYTHONPATH`, use an empty output directory and
retain the plan hash printed before executing the run.

```sh
python replay.py plan INPUTS NATIVE_BUNDLE CACHE OUTPUT
python replay.py run INPUTS NATIVE_BUNDLE CACHE OUTPUT PLAN_SHA256
python replay.py verify INPUTS NATIVE_BUNDLE CACHE OUTPUT PLAN_SHA256
```

`verify` reconstructs the frozen plan, candidate and test payload hashes,
per-container condition identities, and serialized worker result hashes. It
recomputes the summary from the full receipts without launching containers or
contacting a provider. The verifier checks consistency within the retained
archive. Independent execution attestation is a separate verification step.

The completed [summary](summary.json) binds the predeclared plan SHA-256
`61673a2ff50a48873721a8612c591893c7e3321944259bfbfaee5acd6ae65c04`
and the 1,270 captured judgments. The retained archive has SHA-256
`ec0dc839ef84ae2e47fac821771785ad305c0bd9252e69752aec5c24737113a9`.
All measurements used saved answers.
