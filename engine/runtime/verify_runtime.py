"""Check a local evaluator and optional parser against the pinned package inventories.

This verifies installed versions and representative quantum operations, not image-byte
identity, build provenance, or the semantic adequacy of benchmark tasks.
"""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

DEFAULT_FINGERPRINT = Path(__file__).with_name("package-fingerprint.json")
IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")
PARSER_QISKIT = "2.5.2"
SMOKE = """import json, sys, numpy, qiskit, scipy
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector
circuit = QuantumCircuit(2)
circuit.h(0)
circuit.cx(0, 1)
actual = Statevector.from_instruction(circuit).data
expected = numpy.array([2**-0.5, 0, 0, 2**-0.5])
if not numpy.allclose(actual, expected, rtol=0, atol=1e-12):
    raise RuntimeError("Bell-state smoke check failed")
print(json.dumps({"python_version": sys.version.split()[0],
                  "qiskit_version": qiskit.__version__,
                  "numpy_version": numpy.__version__,
                  "scipy_version": scipy.__version__}, sort_keys=True))
"""
QASM3_SMOKE = """from qiskit import QuantumCircuit, qasm3
from qiskit.quantum_info import Operator

circuit = QuantumCircuit(2, 2)
circuit.h(0)
circuit.cx(0, 1)
restored = qasm3.loads(qasm3.dumps(circuit))
if not Operator(restored).equiv(Operator(circuit)):
    raise RuntimeError("OpenQASM 3 round-trip smoke check failed")
"""


def _run(command: list[str], *, timeout: int = 120) -> str:
    result = subprocess.run(command, capture_output=True, text=True, check=True, timeout=timeout)
    return result.stdout.strip()


def _package_fingerprint(output: str) -> tuple[int, str]:
    lines = sorted(output.splitlines())
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    return len(lines), hashlib.sha256(payload).hexdigest()


def _in_container(image: str, docker: str, *command: str) -> str:
    return _run(
        [
            docker,
            "run",
            "--rm",
            "--pull=never",
            "--platform",
            "linux/amd64",
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,size=64m",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            image,
            *command,
        ]
    )


def _observe(image: str, docker: str) -> tuple[dict, list[str], list[str]]:
    image_info = json.loads(
        _run(
            [
                docker,
                "image",
                "inspect",
                "--platform",
                "linux/amd64",
                image,
                "--format",
                "{{json .}}",
            ]
        )
    )
    if not isinstance(image_info, dict) or image_info.get("Id") != image:
        raise ValueError("Docker did not resolve the declared image ID")
    platform = f"{image_info.get('Os')}/{image_info.get('Architecture')}"
    if platform != "linux/amd64":
        raise ValueError("Runtime image is not Linux/amd64")
    rootfs = image_info.get("RootFS")
    layers = rootfs.get("Layers") if isinstance(rootfs, dict) else None
    if (
        not isinstance(layers, list)
        or not layers
        or not all(isinstance(layer, str) and IMAGE_ID.fullmatch(layer) for layer in layers)
    ):
        raise ValueError("Docker did not report the image layers")

    python_packages = _in_container(image, docker, "python", "-m", "pip", "freeze")
    python_count, python_digest = _package_fingerprint(python_packages)
    debian_count, debian_digest = _package_fingerprint(
        _in_container(image, docker, "dpkg-query", "-W")
    )
    versions = json.loads(_in_container(image, docker, "python", "-c", SMOKE))
    observed = {
        "platform": platform,
        **versions,
        "python_package_count": python_count,
        "python_packages_sha256": python_digest,
        "debian_package_count": debian_count,
        "debian_packages_sha256": debian_digest,
    }
    return observed, python_packages.splitlines(), layers


def inspect(image: str, docker: str, fingerprint: Path, *, parser_image: str | None = None) -> dict:
    if not IMAGE_ID.fullmatch(image):
        raise ValueError("Use an immutable local sha256 image reference")
    if parser_image is not None and (parser_image == image or not IMAGE_ID.fullmatch(parser_image)):
        raise ValueError("Use a distinct immutable local sha256 image reference for the parser")
    expected_bytes = fingerprint.read_bytes()
    expected = json.loads(expected_bytes)
    if (
        not isinstance(expected, dict)
        or expected.get("schema_version") != "1"
        or expected.get("platform") != "linux/amd64"
    ):
        raise ValueError("Unsupported runtime fingerprint")
    observed, packages, layers = _observe(image, docker)
    mismatches = sorted(key for key, value in observed.items() if expected.get(key) != value)
    report = {
        "status": "package_fingerprint_mismatch" if mismatches else "matching_package_fingerprint",
        "image_ref": image,
        "platform_image_id": image,
        "fingerprint_file_sha256": hashlib.sha256(expected_bytes).hexdigest(),
        "package_counts": {
            "python": observed["python_package_count"],
            "debian": observed["debian_package_count"],
        },
        "observed": observed,
        "mismatched_fields": mismatches,
        "byte_identical_to_historical_image": "not_established",
        "publication_eligible": False,
    }
    if mismatches:
        return report
    _in_container(image, docker, "python", "-c", QASM3_SMOKE)
    report["functional_checks"] = {"bell_state": "passed", "qasm3_roundtrip": "passed"}
    if parser_image is None:
        return report

    parser, _, parser_layers = _observe(parser_image, docker)
    expected_package = f"qiskit=={expected['qiskit_version']}"
    if packages.count(expected_package) != 1:
        raise ValueError("The evaluator inventory lacks its expected Qiskit package")
    parser_packages = [
        f"qiskit=={PARSER_QISKIT}" if line == expected_package else line for line in packages
    ]
    _, parser_digest = _package_fingerprint("\n".join(parser_packages))
    parser_expected = {
        **observed,
        "qiskit_version": PARSER_QISKIT,
        "python_packages_sha256": parser_digest,
    }
    parser_mismatches = [key for key, value in parser.items() if parser_expected.get(key) != value]
    if len(parser_layers) <= len(layers) or parser_layers[: len(layers)] != layers:
        parser_mismatches.append("base_layers")
    report["parser"] = {
        "image_ref": parser_image,
        "observed": parser,
        "mismatched_fields": sorted(parser_mismatches),
        "evaluator_layer_count": len(layers),
        "parser_layer_count": len(parser_layers),
    }
    if parser_mismatches:
        report["status"] = "parser_fingerprint_mismatch"
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("--parser-image")
    parser.add_argument("--docker", default="docker")
    parser.add_argument("--fingerprint", type=Path, default=DEFAULT_FINGERPRINT)
    args = parser.parse_args()
    try:
        report = inspect(args.image, args.docker, args.fingerprint, parser_image=args.parser_image)
    except (OSError, ValueError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        error = {"status": "runtime_probe_failed", "error": type(exc).__name__}
        if isinstance(exc, subprocess.CalledProcessError):
            error["return_code"] = exc.returncode
            error["stderr_tail"] = (exc.stderr or "")[-1000:]
        print(json.dumps(error))
        raise SystemExit(2) from exc
    print(json.dumps(report, sort_keys=True))
    if report["status"] != "matching_package_fingerprint":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
