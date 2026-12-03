# Original Bell sampling references on Windows

The pinned normal and hard references passed all 48 planned runs on Windows
with Python 3.12.14, Qiskit 2.4.2, Aer 0.17.0 and qiskit-ibm-runtime 0.45.0.
The 24 direct runs used the unchanged native worker. A separate 24 runs
observed one entry-point call and the returned value per run. Every process
exited zero and the worker reported completed tests. Both output streams
were empty in all cases.

| Task | Six observed returns, three per suite |
| --- | --- |
| 1 | 1,000 counts each, all on `00` and `11`. The `00` count ranged from 479 to 519. |
| 14 | 100 bitstrings each, all `00` or `11`. The `00` count ranged from 40 to 54. |
| 15 | 1,000 counts each. The noisy references returned 71 to 89 counts on `01` and `10` combined. |
| 31 | Seed 42 returned exactly `{"00": 521, "11": 503}` in all six runs, with 1,024 total shots. |

For Task 31, the reference and private expected value agree under the observed
local Aer execution. This resolves the specific local question raised by the
generic Runtime default of 4,096 shots. The public prompt still leaves the shot
count and Bell variant unspecified. The Task 14 reference fulfilled the
100-shot requirement, while the earlier returned-data controls show that the
same original test accepts a two-item list. Task 15's observed counts reflect
the reference's particular FakeBelemV2 setup. Six samples per task provide a
reference check and do not estimate a benchmark-wide failure rate.

[Outcomes](outcomes.json) retain every worker verdict and the exact observed
returns, including the order of all Task 14 bitstrings. The [process report](report.json)
is the original v2 report, with the size and hash of each recorded file and the
relative directories found in each case. [Provenance](provenance.json) binds the
runtime, reference payloads, frozen roster and each artifact. The complete raw
v2 capture, including its machine-specific plan, is retained locally. The public
files omit the local executable path and package cache contents.

The October attempt stopped after 13 complete process records. The next attempt
completed all 48 processes, but its first recorder omitted nested package cache
directories from the manifest. The verifier rejected that capture. Both prior
captures and the first recorder's source remain preserved locally. The corrected
recorder saved nested files and empty directories. Its full rerun used the
same task payloads, worker, runtime and roster. The frozen plans differ only in
the recorder digest and schema version. The v2 verification checked all 48
records and all 144 recorded directories without executing references again.

The local engine regression passed 1,873 tests with 297 skips and 48 Qiskit
deprecation warnings. That run collected its cases before the recorder fix.
The final focused run passed 33 tests, including the nested-file regression.
Read-only review passed all 15 tests for the recorder. Test scope and raw local
report identities are retained in [verification.json](verification.json).

To reproduce the [declared plan](../../bell-native-diagnostic-plan.md), use
the locked engine environment from `engine/` with a verified dataset cache and
an installed Python environment matching the declared dependencies. Choose a
fresh output directory. Use `verify` against the new capture in its capture
environment.

```sh
python ../docs/reliability-evidence/bell_native_diagnostic.py run CACHE RUNTIME_PYTHON NEW_OUTPUT
python ../docs/reliability-evidence/bell_native_diagnostic.py verify CACHE RUNTIME_PYTHON NEW_OUTPUT
```

This experiment ran trusted reference programs in fresh Windows host processes.
It records original test behavior and observed return values. Docker isolation,
other-runtime reproducibility, independent task admission and model scores
remain outside this evidence.
