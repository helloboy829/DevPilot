"""Bounded, immutable AES-GCM storage for DAT-03 candidate payloads."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_ARTIFACT_ID = re.compile(r"^cand_[0-9a-f]{32}$")
_HASH = re.compile(r"^[0-9a-f]{64}$")
_KEY_VERSION = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_MAX_FIELD_CHARS = 128
_MAX_CANDIDATE_PAYLOAD_BYTES = 10 * 1024 * 1024
_MAGIC = b"devpilot-material-candidate-artifact.v1\0"


class CandidateArtifactStoreError(Exception):
    """Non-content-bearing candidate artifact storage failure."""


class CandidateArtifactConflict(CandidateArtifactStoreError):
    """An immutable candidate artifact ID is already bound to other data."""


@dataclass(frozen=True)
class CandidateArtifactBinding:
    owner_id: str
    batch_id: str
    component_id: str
    candidate_kind: str
    revision: int

    def __post_init__(self) -> None:
        fields = (self.owner_id, self.batch_id, self.component_id)
        if any(type(value) is not str or not 1 <= len(value) <= _MAX_FIELD_CHARS for value in fields):
            raise ValueError("Invalid candidate artifact binding")
        if self.candidate_kind not in {"input", "reference"}:
            raise ValueError("Invalid candidate artifact binding")
        if type(self.revision) is not int or self.revision < 1:
            raise ValueError("Invalid candidate artifact binding")

    def as_dict(self) -> dict[str, str | int]:
        return {
            "owner_id": self.owner_id,
            "batch_id": self.batch_id,
            "component_id": self.component_id,
            "candidate_kind": self.candidate_kind,
            "revision": self.revision,
        }


class MaterialCandidateArtifactStore:
    """Encrypt canonical candidate JSON and publish each ID only once."""

    max_payload_bytes = _MAX_CANDIDATE_PAYLOAD_BYTES

    def __init__(self, root: Path | str, key: bytes):
        if type(key) is not bytes:
            raise CandidateArtifactStoreError("Candidate artifact encryption key is invalid")
        try:
            encoded_key = key.decode("ascii")
            raw_key = base64.b64decode(encoded_key, altchars=b"-_", validate=True)
            if len(raw_key) != 32:
                raise ValueError
            self._cipher = AESGCM(raw_key)
        except (UnicodeError, binascii.Error, ValueError, TypeError):
            raise CandidateArtifactStoreError("Candidate artifact encryption key is missing or invalid") from None
        try:
            configured_root = Path(root).expanduser()
            if not configured_root.is_absolute() or "\0" in str(configured_root):
                raise ValueError
            self.root = configured_root.absolute()
            if any(path.is_symlink() for path in (self.root, *self.root.parents)):
                raise CandidateArtifactStoreError("Candidate artifact storage path is invalid")
            if self.root.exists() and not self.root.is_dir():
                raise CandidateArtifactStoreError("Candidate artifact storage path is invalid")
        except (OSError, ValueError, TypeError):
            raise CandidateArtifactStoreError("Candidate artifact storage path is invalid") from None
        self.key_version = hashlib.sha256(raw_key).hexdigest()[:16]

    @classmethod
    def from_environment(cls) -> MaterialCandidateArtifactStore | None:
        root = os.environ.get("DEVPILOT_MATERIAL_CANDIDATE_DIR")
        encoded_key = os.environ.get("DEVPILOT_MATERIAL_CANDIDATE_ENCRYPTION_KEY")
        if not root or not encoded_key:
            return None
        if not Path(root).expanduser().is_absolute():
            raise CandidateArtifactStoreError("Candidate artifact storage path is invalid")
        try:
            key = encoded_key.encode("ascii")
        except UnicodeError:
            raise CandidateArtifactStoreError("Candidate artifact encryption key is invalid") from None
        return cls(root, key)

    def _artifact_path(self, artifact_id: str) -> Path:
        if type(artifact_id) is not str or not _ARTIFACT_ID.fullmatch(artifact_id):
            raise CandidateArtifactStoreError("Candidate artifact identifier is invalid")
        if self.root.is_symlink():
            raise CandidateArtifactStoreError("Candidate artifact storage path is invalid")
        shard = self.root / artifact_id[5:7]
        if shard.is_symlink():
            raise CandidateArtifactStoreError("Candidate artifact storage path is invalid")
        return shard / f"{artifact_id}.bin"

    @staticmethod
    def _associated_data(artifact_id: str, binding: CandidateArtifactBinding) -> bytes:
        metadata = {"artifact_id": artifact_id, **binding.as_dict()}
        return _MAGIC + json.dumps(metadata, sort_keys=True, separators=(",", ":")).encode("utf-8")

    @staticmethod
    def _validate_payload(payload: bytes) -> None:
        if type(payload) is not bytes or not 1 <= len(payload) <= _MAX_CANDIDATE_PAYLOAD_BYTES:
            raise CandidateArtifactStoreError("Candidate artifact payload is invalid")
        try:
            parsed = json.loads(payload.decode("utf-8"))
            canonical = json.dumps(
                parsed,
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        except (UnicodeError, ValueError, TypeError, json.JSONDecodeError):
            raise CandidateArtifactStoreError("Candidate artifact payload is invalid") from None
        if canonical != payload:
            raise CandidateArtifactStoreError("Candidate artifact payload is invalid")

    @staticmethod
    def _reject_symlink(path: Path) -> None:
        try:
            if path.is_symlink():
                raise CandidateArtifactStoreError("Candidate artifact storage path is invalid")
        except OSError:
            raise CandidateArtifactStoreError("Candidate artifact storage is unavailable") from None

    def _ensure_shard(self, shard: Path) -> None:
        if self.root.is_symlink():
            raise CandidateArtifactStoreError("Candidate artifact storage path is invalid")
        missing = []
        current = shard
        while not current.exists():
            missing.append(current)
            if current == current.parent:
                break
            current = current.parent
        for directory in reversed(missing):
            self._reject_symlink(directory.parent)
            try:
                directory.mkdir()
            except FileExistsError:
                if not directory.is_dir():
                    raise CandidateArtifactStoreError("Candidate artifact storage is unavailable") from None
            except OSError:
                raise CandidateArtifactStoreError("Candidate artifact storage is unavailable") from None
        self._reject_symlink(self.root)
        self._reject_symlink(shard)
        if not shard.is_dir():
            raise CandidateArtifactStoreError("Candidate artifact storage is unavailable")

    def _decrypt(self, artifact_id: str, sealed: bytes, binding: CandidateArtifactBinding) -> bytes:
        try:
            if type(sealed) is not bytes or len(sealed) < len(_MAGIC) + 12 + 16 or not sealed.startswith(_MAGIC):
                raise ValueError
            nonce_start = len(_MAGIC)
            nonce = sealed[nonce_start : nonce_start + 12]
            ciphertext = sealed[nonce_start + 12 :]
            plaintext = self._cipher.decrypt(nonce, ciphertext, self._associated_data(artifact_id, binding))
            self._validate_payload(plaintext)
            return plaintext
        except (InvalidTag, ValueError, TypeError, CandidateArtifactStoreError):
            raise CandidateArtifactStoreError("Candidate artifact is unavailable or failed integrity checks") from None

    def _read_sealed(self, path: Path) -> bytes:
        self._reject_symlink(path)
        try:
            with path.open("rb") as stream:
                sealed = stream.read(len(_MAGIC) + 12 + _MAX_CANDIDATE_PAYLOAD_BYTES + 17)
                if len(sealed) > len(_MAGIC) + 12 + _MAX_CANDIDATE_PAYLOAD_BYTES + 16:
                    raise CandidateArtifactStoreError("Candidate artifact is unavailable or failed integrity checks")
                return sealed
        except CandidateArtifactStoreError:
            raise
        except OSError:
            raise CandidateArtifactStoreError("Candidate artifact is unavailable") from None

    def _receipt(self, artifact_id: str, payload: bytes) -> dict[str, int | str]:
        return {
            "artifact_id": artifact_id,
            "sha256": hashlib.sha256(payload).hexdigest(),
            "size_bytes": len(payload),
            "key_version": self.key_version,
        }

    def write(self, artifact_id: str, payload: bytes, binding: CandidateArtifactBinding) -> dict[str, int | str]:
        path = self._artifact_path(artifact_id)
        if not isinstance(binding, CandidateArtifactBinding):
            raise CandidateArtifactStoreError("Candidate artifact binding is invalid")
        self._validate_payload(payload)
        aad = self._associated_data(artifact_id, binding)
        expected = self._receipt(artifact_id, payload)
        shard = path.parent
        self._ensure_shard(shard)
        if path.exists():
            existing = self._decrypt(artifact_id, self._read_sealed(path), binding)
            if existing != payload:
                raise CandidateArtifactConflict("Candidate artifact identifier is already occupied")
            return expected

        nonce = os.urandom(12)
        sealed = _MAGIC + nonce + self._cipher.encrypt(nonce, payload, aad)
        fd = -1
        temporary: str | None = None
        try:
            fd, temporary = tempfile.mkstemp(prefix=f".{artifact_id}.", suffix=".tmp", dir=shard)
            if os.name == "posix":
                os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as output:
                fd = -1
                output.write(sealed)
                output.flush()
                os.fsync(output.fileno())
            self._reject_symlink(path)
            try:
                os.link(temporary, path)
            except FileExistsError:
                existing = self._decrypt(artifact_id, self._read_sealed(path), binding)
                if existing != payload:
                    raise CandidateArtifactConflict("Candidate artifact identifier is already occupied")
        except CandidateArtifactStoreError:
            raise
        except OSError:
            raise CandidateArtifactStoreError("Candidate artifact storage is unavailable") from None
        finally:
            if fd >= 0:
                os.close(fd)
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass
                except OSError:
                    raise CandidateArtifactStoreError("Candidate artifact storage is unavailable") from None
        return expected

    def read(
        self,
        artifact_id: str,
        expected_sha256: str,
        expected_size_bytes: int,
        binding: CandidateArtifactBinding,
    ) -> bytes:
        path = self._artifact_path(artifact_id)
        if not isinstance(binding, CandidateArtifactBinding):
            raise CandidateArtifactStoreError("Candidate artifact binding is invalid")
        if type(expected_sha256) is not str or not _HASH.fullmatch(expected_sha256) or type(expected_size_bytes) is not int or not 1 <= expected_size_bytes <= _MAX_CANDIDATE_PAYLOAD_BYTES:
            raise CandidateArtifactStoreError("Candidate artifact integrity metadata is invalid")
        payload = self._decrypt(artifact_id, self._read_sealed(path), binding)
        if len(payload) != expected_size_bytes or hashlib.sha256(payload).hexdigest() != expected_sha256:
            raise CandidateArtifactStoreError("Candidate artifact failed integrity checks")
        return payload
