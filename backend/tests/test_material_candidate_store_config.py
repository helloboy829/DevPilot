from __future__ import annotations

import base64
from types import SimpleNamespace

import pytest

from app.evaluation.material_candidate_store import MaterialCandidateArtifactStore
from app.gateway.deps import configure_evaluation_material_candidate_store

KEY = base64.urlsafe_b64encode(bytes(range(32))).decode("ascii")
ROOT_ENV = "DEVPILOT_MATERIAL_CANDIDATE_DIR"
KEY_ENV = "DEVPILOT_MATERIAL_CANDIDATE_ENCRYPTION_KEY"


def fake_app():
    return SimpleNamespace(state=SimpleNamespace())


def clear_candidate_store_environment(monkeypatch):
    monkeypatch.delenv(ROOT_ENV, raising=False)
    monkeypatch.delenv(KEY_ENV, raising=False)


@pytest.mark.parametrize("missing", [ROOT_ENV, KEY_ENV])
def test_missing_candidate_store_configuration_leaves_service_unavailable(monkeypatch, tmp_path, missing):
    clear_candidate_store_environment(monkeypatch)
    monkeypatch.setenv(ROOT_ENV, str(tmp_path))
    monkeypatch.setenv(KEY_ENV, KEY)
    monkeypatch.delenv(missing, raising=False)
    app = fake_app()

    configure_evaluation_material_candidate_store(app)

    assert app.state.evaluation_material_candidate_store is None


@pytest.mark.parametrize(
    ("root", "key"),
    [("", KEY), ("relative/path", KEY), ("/tmp/unused", "not-base64!")],
)
def test_invalid_candidate_store_configuration_fails_closed(monkeypatch, root, key):
    monkeypatch.setenv(ROOT_ENV, root)
    monkeypatch.setenv(KEY_ENV, key)
    app = fake_app()

    configure_evaluation_material_candidate_store(app)

    assert app.state.evaluation_material_candidate_store is None


def test_valid_candidate_store_configuration_uses_only_candidate_environment(monkeypatch, tmp_path):
    clear_candidate_store_environment(monkeypatch)
    monkeypatch.setenv(ROOT_ENV, str(tmp_path / "candidate-store"))
    monkeypatch.setenv(KEY_ENV, KEY)
    app = fake_app()

    configure_evaluation_material_candidate_store(app)

    store = app.state.evaluation_material_candidate_store
    assert isinstance(store, MaterialCandidateArtifactStore)
    assert store.root == (tmp_path / "candidate-store").absolute()


def test_symlink_candidate_root_configuration_leaves_service_unavailable(monkeypatch, tmp_path):
    clear_candidate_store_environment(monkeypatch)
    actual_root = tmp_path / "actual"
    actual_root.mkdir()
    linked_root = tmp_path / "linked"
    try:
        linked_root.symlink_to(actual_root, target_is_directory=True)
    except (OSError, NotImplementedError) as error:
        pytest.skip(f"directory symlinks unavailable: {error}")
    monkeypatch.setenv(ROOT_ENV, str(linked_root))
    monkeypatch.setenv(KEY_ENV, KEY)
    app = fake_app()

    configure_evaluation_material_candidate_store(app)

    assert app.state.evaluation_material_candidate_store is None
