"""Verify detached signatures using an operator-supplied OpenSSH signer policy."""

import hashlib
import os
import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

SIGNATURE_NAMESPACE = "graybench-ledger-bundle-v1@github.com"
MAX_SIGNATURE_BYTES = 64 * 1024
MAX_SIGNER_POLICY_BYTES = 1024 * 1024


def _read_regular_file(path: Path, *, limit: int, label: str) -> bytes:
    if not path.is_file():
        raise ValueError(f"{label} must be a regular file")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError(f"{label} must be a regular file")
        raw = stream.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ValueError(f"{label} is empty or exceeds its size limit")
    return raw


def ssh_keygen_path() -> str:
    leaf = "ssh-keygen.exe" if os.name == "nt" else "ssh-keygen"
    for entry in os.get_exec_path():
        folder = Path(entry)
        # Pass the full candidate to avoid implicit working-directory lookup on Windows.
        if folder.is_absolute() and (executable := shutil.which(str(folder / leaf))):
            return executable
    raise ValueError("Signature verification requires OpenSSH ssh-keygen on the absolute PATH")


@dataclass(frozen=True)
class BundleSignature:
    path: Path
    allowed_signers: Path
    signer: str

    def verify(self, manifest: bytes) -> dict:
        if not self.signer or any(c.isspace() or not c.isprintable() for c in self.signer):
            raise ValueError("Expected signer must be a nonempty OpenSSH principal")
        signature = _read_regular_file(
            self.path, limit=MAX_SIGNATURE_BYTES, label="Ledger bundle signature"
        )
        signers = _read_regular_file(
            self.allowed_signers, limit=MAX_SIGNER_POLICY_BYTES, label="Allowed signers policy"
        )
        executable = ssh_keygen_path()
        # Stage the exact bytes recorded in the result for the external verifier.
        with TemporaryDirectory(prefix="graybench-ledger-signature-") as temporary:
            signature_path = Path(temporary) / "manifest.sig"
            signers_path = Path(temporary) / "allowed_signers"
            signature_path.write_bytes(signature)
            signers_path.write_bytes(signers)
            try:
                verification = subprocess.run(
                    [
                        executable,
                        "-Y",
                        "verify",
                        "-n",
                        SIGNATURE_NAMESPACE,
                        "-I",
                        self.signer,
                        "-f",
                        str(signers_path),
                        "-s",
                        str(signature_path),
                    ],
                    input=manifest,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                    check=False,
                )
            except FileNotFoundError as error:
                raise ValueError("OpenSSH ssh-keygen became unavailable") from error
            except subprocess.TimeoutExpired as error:
                raise ValueError("Ledger bundle signature verification timed out") from error
        if verification.returncode != 0:
            raise ValueError("Ledger bundle signature did not verify for the requested signer")
        return {
            "scheme": "openssh-sshsig-v1",
            "verified": True,
            "signer": self.signer,
            "namespace": SIGNATURE_NAMESPACE,
            "signature_sha256": hashlib.sha256(signature).hexdigest(),
            "allowed_signers_sha256": hashlib.sha256(signers).hexdigest(),
        }
