# Evaluator runtime reproduction

The original evaluator image is pinned as
`sha256:2fc74bd3dd29a28154c566e21610072e24cda279c3d03f3ab8cd27f33c9b27bd`.
The root `Dockerfile` pins its Python base image and hashes its Python distributions,
but `apt-get update` uses live Debian mirrors. A local no-cache rebuild on
2026-09-28 produced a different image and upgraded three `libheif` packages
from `1.19.8-1+deb13u1` to `1.23.4-1~deb13u1`. That drift is enough to make
the root Dockerfile an unsuitable recipe for reproducing the original runtime.

`Dockerfile.pinned` uses the same digest-pinned Python base and hash-locked
Python requirements with Debian snapshot archives at `20260913T080000Z` and
explicit `graphviz` and `libgomp1` pins. Build both Linux/amd64 targets from the
repository root with BuildKit. The QPY parser target extends the evaluator stage and installs
the hash-pinned Qiskit 2.5.2 wheel. Use the same builder and leave its cache
enabled for the parser build so the image pair shares the evaluator's actual
layers. [Docker build targets](https://docs.docker.com/build/building/multi-stage/)

```sh
docker build --load --no-cache --platform linux/amd64 --target evaluator -f engine/runtime/Dockerfile.pinned -t graybench-evaluator:reproduced .
docker build --load --platform linux/amd64 --target qpy-parser -f engine/runtime/Dockerfile.pinned -t graybench-qpy-parser:reproduced .
docker image inspect graybench-evaluator:reproduced --format '{{.Id}}'
docker image inspect graybench-qpy-parser:reproduced --format '{{.Id}}'
python engine/runtime/verify_runtime.py EVALUATOR_IMAGE_ID --parser-image PARSER_IMAGE_ID
```

Replace the image placeholders with the full `sha256:` IDs from inspection.
With no explicit target, the Dockerfile outputs the evaluator. The
[historical parser Dockerfile](../parser/Dockerfile) is available for
replaying the original local image pair.

The verifier requires an immutable local `sha256:` image reference. It checks
the selected Linux/amd64 image with no network access, a read-only filesystem,
and a temporary `/tmp` mount. It fingerprints the sorted `pip freeze` and
`dpkg-query -W` inventories with LF line endings and a final newline, compares
counts and hashes to `package-fingerprint.json`, and runs a two-qubit Bell-state
Qiskit smoke test. Given a parser image, it also checks that its layer list
extends the exact evaluator layers and that the package inventories differ
only in the Qiskit version, from 2.4.2 to 2.5.2. An observed mismatch exits 1.
An incomplete Docker or probe result exits 2. A match exits 0 and reports
`matching_package_fingerprint`.

For Docker qualification, set `GRAYBENCH_TEST_IMAGE` and
`GRAYBENCH_TEST_PARSER_IMAGE` to the two inspected IDs. Run from `engine/`.

```sh
uv run --locked --extra dataset --extra qiskit pytest -q tests/test_runtime_reproduction.py tests/test_runtime_parser_reproduction.py tests/test_file_judge.py
```

Save the build logs, verifier output and the image IDs alongside the test
report. Freeze the inspected evaluator with
`--image` and the parser with `--parser-image` in new Protected plans.

The focused regression passed 15 local tests and skipped 29 Docker tests.
BuildKit could not open the Docker Desktop Linux engine on this host, so
the clean build and container integration still require a Docker-enabled
reproduction. The local regression report SHA-256 is
`b5e9f20f705fe4650ec6a62887d40d23ae9ba50d74f006a6a4d30e53d7db618f`.

## Download and source-build audit

The Linux/amd64 base manifest, config, and all four layers matched the
Docker Hub digests. The three Debian snapshot package indexes matched
their release metadata, and the two explicitly pinned Debian packages
matched their index hashes. The Debian release signatures and the full
transitive installation still require verification in the image build.
[Debian Snapshot](https://snapshot.debian.org/)

For CPython 3.12 on Linux/amd64, 95 evaluator wheels and the QPY parser's
Qiskit wheel matched their lock hashes. The remaining evaluator package,
`pylatexenc==2.10`, ships as a source archive and matched its recorded hash.
Pip's default source build was able to request an unpinned Setuptools
version even with runtime requirements in hash-checking mode.
[PyPI release files](https://pypi.org/project/pylatexenc/2.10/#files)
[Pip build isolation and fallback behavior](https://pip.pypa.io/en/stable/reference/build-system/)

The pinned recipe now installs the hash-locked Setuptools wheel into a
temporary build directory. Pip uses that directory during the runtime
install and builds only `pylatexenc` from source. The build directory is
removed before the layer is committed. In an offline CPython 3.12 test on
Windows, the default source build failed while resolving Setuptools. The
pinned build installed `pylatexenc==2.10` and left Setuptools out of the
runtime inventory. An incorrect build-tool hash was rejected.

The focused runtime and file-judge tests passed 12 cases and skipped 29.
The complete Linux/amd64 evaluator and parser image build remains pending
while the local Docker engine is unavailable.

| Evidence | SHA-256 |
| --- | --- |
| Docker Hub and Debian snapshot downloads | `398b1c9d3f22ad3487c6f7b9962da5ab18c58484d6bf3a42a4532db7a266d7c2` |
| Runtime wheel hashes | `198cfd900ee275231b529a8fb1a633cd2a4015102daf73edd7517aac5da87815` |
| Source archive hash | `a69149754af5e4ca9d58d59e406fc113624ebcbfa6260bb0cc4aaeae97f2369f` |
| Offline source build | `8d6232c916a27581fcce26f6f173ef6f53b0bd3098d5d27fa33e49fdd1282125` |
| Focused regression JUnit | `663064a02ca395b2f3464711ff8bbddd89c4f26ac6f9a8c0ccd9eb4423306eba` |

## Earlier single-image reproduction

On the local Docker host, a no-cache build of the earlier single-target recipe produced runnable
image digest
`sha256:42ac1ae9115df9d72697f5d14b58215217f1ee49e2ed35b57bd4eebad03e4ba2`.
Both that image and the original passed the committed fingerprint: 96 Python
packages, 157 Debian packages, Python 3.12.14, Qiskit 2.4.2, NumPy 2.2.4, and
SciPy 1.18.1. The rebuilt digest also passed the complete local engine suite:
1,431 passed, 5 skipped, and 6 expected failures. The two images have different
image and layer digests. The verifier does not establish byte identity, build
provenance, dependency integrity beyond these
inventories, task correctness, or publication eligibility. Independent hosts
still need to reproduce this check, and a new image is a distinct evaluation
condition unless comparability is established. Do not silently replace the
historical image in existing campaigns.
