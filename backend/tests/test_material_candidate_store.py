from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import FrozenInstanceError

import pytest

from app.evaluation.material_candidate_store import (
    CandidateArtifactBinding,
    CandidateArtifactConflict,
    CandidateArtifactStoreError,
    MaterialCandidateArtifactStore,
)

KEY = base64.urlsafe_b64encode(bytes(range(32)))
ARTIFACT_ID = "cand_" + "a" * 32
BINDING = CandidateArtifactBinding(
    owner_id="owner-1",
    batch_id="batch-1",
    component_id="component-1",
    candidate_kind="input",
    revision=1,
)
PAYLOAD = json.dumps(
    {
        "candidate_rows": [{"ordinal": 0, "value": "synthetic candidate"}],
        "source_locator_manifest": {"version": 1, "locators": ["synthetic://source/1"]},
    },
    ensure_ascii=False,
    sort_keys=True,
    separators=(",", ":"),
).encode("utf-8")


def store_at(tmp_path):
    return MaterialCandidateArtifactStore(tmp_path / "candidate-artifacts", KEY)


def test_candidate_store_round_trip_encrypts_payload_and_returns_integrity_receipt(tmp_path):
    store = store_at(tmp_path)

    receipt = store.write(ARTIFACT_ID, PAYLOAD, BINDING)

    assert receipt == {
        "artifact_id": ARTIFACT_ID,
        "sha256": hashlib.sha256(PAYLOAD).hexdigest(),
        "size_bytes": len(PAYLOAD),
        "key_version": store.key_version,
    }
    assert store.read(ARTIFACT_ID, receipt["sha256"], receipt["size_bytes"], BINDING) == PAYLOAD
    stored_files = list((tmp_path / "candidate-artifacts").rglob("*.bin"))
    assert len(stored_files) == 1
    assert PAYLOAD not in stored_files[0].read_bytes()


def test_binding_is_frozen_and_rejects_unsupported_candidate_kind():
    with pytest.raises(FrozenInstanceError):
        BINDING.revision = 2
    with pytest.raises(ValueError):
        CandidateArtifactBinding("owner-1", "batch-1", "component-1", "other", 1)


@pytest.mark.parametrize(
    "binding",
    [
        CandidateArtifactBinding("owner-2", "batch-1", "component-1", "input", 1),
        CandidateArtifactBinding("owner-1", "batch-2", "component-1", "input", 1),
        CandidateArtifactBinding("owner-1", "batch-1", "component-2", "input", 1),
        CandidateArtifactBinding("owner-1", "batch-1", "component-1", "reference", 1),
        CandidateArtifactBinding("owner-1", "batch-1", "component-1", "input", 2),
    ],
)
def test_read_rejects_any_binding_mismatch(tmp_path, binding):
    store = store_at(tmp_path)
    receipt = store.write(ARTIFACT_ID, PAYLOAD, BINDING)

    with pytest.raises(CandidateArtifactStoreError):
        store.read(ARTIFACT_ID, receipt["sha256"], receipt["size_bytes"], binding)


def test_read_rejects_tampered_authentication_tag(tmp_path):
    store = store_at(tmp_path)
    receipt = store.write(ARTIFACT_ID, PAYLOAD, BINDING)
    artifact_path = next((tmp_path / "candidate-artifacts").rglob("*.bin"))
    ciphertext = bytearray(artifact_path.read_bytes())
    ciphertext[-1] ^= 1
    artifact_path.write_bytes(ciphertext)

    with pytest.raises(CandidateArtifactStoreError):
        store.read(ARTIFACT_ID, receipt["sha256"], receipt["size_bytes"], BINDING)


@pytest.mark.parametrize(
    ("expected_hash", "expected_size"),
    [
        ("0" * 64, len(PAYLOAD)),
        (hashlib.sha256(PAYLOAD).hexdigest(), len(PAYLOAD) + 1),
        ("not-a-hash", len(PAYLOAD)),
    ],
)
def test_read_rejects_wrong_expected_integrity_metadata(tmp_path, expected_hash, expected_size):
    store = store_at(tmp_path)
    store.write(ARTIFACT_ID, PAYLOAD, BINDING)

    with pytest.raises(CandidateArtifactStoreError):
        store.read(ARTIFACT_ID, expected_hash, expected_size, BINDING)


@pytest.mark.parametrize("artifact_id", ["../escape", "", "cand_ABC", "cand_" + "g" * 32])
def test_invalid_artifact_id_fails_closed(tmp_path, artifact_id):
    store = store_at(tmp_path)

    with pytest.raises(CandidateArtifactStoreError):
        store.write(artifact_id, PAYLOAD, BINDING)


@pytest.mark.parametrize("payload", [b"not-json", b'{ "noncanonical" : true }'])
def test_write_rejects_noncanonical_json_payload(tmp_path, payload):
    store = store_at(tmp_path)

    with pytest.raises(CandidateArtifactStoreError):
        store.write(ARTIFACT_ID, payload, BINDING)


def test_write_is_idempotent_for_same_id_and_content_and_conflicts_for_different_content(tmp_path):
    store = store_at(tmp_path)

    first = store.write(ARTIFACT_ID, PAYLOAD, BINDING)
    second = store.write(ARTIFACT_ID, PAYLOAD, BINDING)

    assert second == first
    changed = PAYLOAD.replace(b"synthetic candidate", b"different candidate")
    with pytest.raises(CandidateArtifactConflict):
        store.write(ARTIFACT_ID, changed, BINDING)


def test_write_failure_does_not_leave_a_readable_partial_artifact(tmp_path, monkeypatch):
    store = store_at(tmp_path)

    def fail_publish(_temporary, _destination):
        raise OSError("synthetic publish failure")

    monkeypatch.setattr("app.evaluation.material_candidate_store.os.link", fail_publish)
    with pytest.raises(CandidateArtifactStoreError):
        store.write(ARTIFACT_ID, PAYLOAD, BINDING)

    assert not list((tmp_path / "candidate-artifacts").rglob("*.bin"))
    assert not list((tmp_path / "candidate-artifacts").rglob("*.tmp"))


def test_symlink_storage_root_is_rejected(tmp_path):
    real_root = tmp_path / "real-root"
    real_root.mkdir()
    link = tmp_path / "linked-root"
    try:
        link.symlink_to(real_root, target_is_directory=True)
    except (OSError, NotImplementedError) as error:
        pytest.skip(f"directory symlinks unavailable: {error}")

    with pytest.raises(CandidateArtifactStoreError):
        MaterialCandidateArtifactStore(link, KEY)


def test_oversized_payload_is_rejected(tmp_path):
    store = store_at(tmp_path)

    with pytest.raises(CandidateArtifactStoreError):
        store.write(ARTIFACT_ID, b" " * (store.max_payload_bytes + 1), BINDING)
