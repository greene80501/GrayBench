"""Verify detached signatures using an operator-supplied OpenSSH signer policy."""

import hashlib
import os
import re
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from graybench.fs_paths import executable_on_absolute_path

SIGNATURE_NAMESPACE = "graybench-ledger-bundle-v1@github.com"
MAX_SIGNATURE_BYTES = 64 * 1024
MAX_SIGNER_POLICY_BYTES = 1024 * 1024


def read_regular_file(path: Path, *, limit: int, label: str) -> bytes:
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
    executable = executable_on_absolute_path("ssh-keygen")
    if executable is None:
        raise ValueError("Signature verification requires OpenSSH ssh-keygen on the absolute PATH")
    return executable


def verify_openssh_signature(
    message: bytes,
    signature: bytes,
    signers: bytes,
    *,
    signer: str,
    namespace: str,
    include_key_fingerprint: bool = False,
    verification_time: str | None = None,
) -> dict:
    if not signer or any(c.isspace() or not c.isprintable() for c in signer):
        raise ValueError("Expected signer must be a nonempty OpenSSH principal")
    executable = ssh_keygen_path()
    # Stage the already captured bytes for the external verifier.
    with TemporaryDirectory(prefix="graybench-detached-signature-") as temporary:
        signature_path = Path(temporary) / "evidence.sig"
        signers_path = Path(temporary) / "allowed_signers"
        signature_path.write_bytes(signature)
        signers_path.write_bytes(signers)
        try:
            verification = subprocess.run(
                [
                    executable,
                    "-Y",
                    "verify",
                    *(["-O", f"verify-time={verification_time}"] if verification_time else []),
                    "-n",
                    namespace,
                    "-I",
                    signer,
                    "-f",
                    str(signers_path),
                    "-s",
                    str(signature_path),
                ],
                input=message,
                stdout=subprocess.PIPE if include_key_fingerprint else subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
                check=False,
            )
        except FileNotFoundError as error:
            raise ValueError("OpenSSH ssh-keygen became unavailable") from error
        except subprocess.TimeoutExpired as error:
            raise ValueError("OpenSSH signature verification timed out") from error
    if verification.returncode != 0:
        raise ValueError("OpenSSH signature did not verify for the requested signer")
    report = {
        "scheme": "openssh-sshsig-v1",
        "verified": True,
        "signer": signer,
        "namespace": namespace,
        "signature_sha256": hashlib.sha256(signature).hexdigest(),
        "allowed_signers_sha256": hashlib.sha256(signers).hexdigest(),
    }
    if include_key_fingerprint:
        # OpenSSH fingerprints the decoded plain key, including for certificates.
        # Names or alternate encodings of a key therefore cannot count twice.
        trace = verification.stdout.strip()
        prefix = f'Good "{namespace}" signature for {signer} with '.encode()
        match = re.fullmatch(rb"[^\r\n]+ key (SHA256:[A-Za-z0-9+/]{43})", trace[len(prefix) :])
        if not trace.startswith(prefix) or match is None:
            raise ValueError("OpenSSH did not identify the verified signing key")
        report["signing_key_fingerprint"] = match[1].decode("ascii")
    return report


@dataclass(frozen=True)
class BundleSignature:
    path: Path
    allowed_signers: Path
    signer: str

    def verify(self, manifest: bytes) -> dict:
        return verify_openssh_signature(
            manifest,
            read_regular_file(
                self.path, limit=MAX_SIGNATURE_BYTES, label="Ledger bundle signature"
            ),
            read_regular_file(
                self.allowed_signers,
                limit=MAX_SIGNER_POLICY_BYTES,
                label="Allowed signers policy",
            ),
            signer=self.signer,
            namespace=SIGNATURE_NAMESPACE,
        )
