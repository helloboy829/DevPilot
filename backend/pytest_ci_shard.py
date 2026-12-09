from __future__ import annotations

from hashlib import sha256
from typing import Any

import pytest


def shard_for_nodeid(nodeid: str, shard_count: int) -> int:
    """Return a stable shard for the test file containing a node ID.

    Some parametrized tests include random values in their node IDs. Hashing
    only the file path keeps every case in that file together across separate
    CI shard collections.
    """
    if shard_count < 1:
        raise ValueError("CI shard count must be at least one")
    test_path = nodeid.partition("::")[0].replace("\\", "/")
    digest = sha256(test_path.encode("utf-8")).digest()
    return int.from_bytes(digest, "big") % shard_count


def validate_shard_options(shard_index: int | None, shard_count: int | None) -> tuple[int, int] | None:
    """Validate pytest shard options, allowing both to be omitted locally."""
    if shard_index is None and shard_count is None:
        return None
    if shard_index is None or shard_count is None:
        raise ValueError("--ci-shard-index and --ci-shard-count must be supplied together")
    if shard_count < 1:
        raise ValueError("--ci-shard-count must be at least one")
    if not 0 <= shard_index < shard_count:
        raise ValueError("--ci-shard-index must be between zero and shard-count minus one")
    return shard_index, shard_count


def _read_shard_options(config: Any) -> tuple[int, int] | None:
    try:
        return validate_shard_options(config.getoption("ci_shard_index"), config.getoption("ci_shard_count"))
    except ValueError as exc:
        raise pytest.UsageError(str(exc)) from exc


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("CI test sharding")
    group.addoption(
        "--ci-shard-index",
        dest="ci_shard_index",
        type=int,
        default=None,
        help="Zero-based deterministic pytest shard index",
    )
    group.addoption(
        "--ci-shard-count",
        dest="ci_shard_count",
        type=int,
        default=None,
        help="Total number of deterministic pytest shards",
    )


def pytest_configure(config: pytest.Config) -> None:
    _read_shard_options(config)


def pytest_collection_modifyitems(session: pytest.Session, config: pytest.Config, items: list[pytest.Item]) -> None:
    del session
    shard_options = _read_shard_options(config)
    if shard_options is None:
        return

    shard_index, shard_count = shard_options
    selected = []
    deselected = []
    for item in items:
        if shard_for_nodeid(item.nodeid, shard_count) == shard_index:
            selected.append(item)
        else:
            deselected.append(item)

    items[:] = selected
    config.hook.pytest_deselected(items=deselected)
