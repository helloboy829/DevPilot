from __future__ import annotations

from pytest_ci_shard import (
    pytest_collection_modifyitems,
    shard_for_nodeid,
    validate_shard_options,
)


def test_nodeid_assignment_is_stable_across_runs():
    nodeid = "tests/test_sample.py::test_case"

    assert shard_for_nodeid(nodeid, 7) == 5
    assert shard_for_nodeid(nodeid, 7) == 5


def test_windows_and_posix_path_separators_share_a_shard():
    assert shard_for_nodeid(r"tests\test_sample.py::test_case", 4) == shard_for_nodeid("tests/test_sample.py::test_case", 4)


def test_randomized_parameter_ids_from_one_file_share_a_shard():
    nodeids = [
        "tests/test_external_qa_metadata.py::test_requires_identity[run_id-a40beed7-b300-41cb-b2a6-d332db14470a]",
        "tests/test_external_qa_metadata.py::test_requires_identity[run_id-fb16198b-e663-4b54-b2eb-ee80a9605d0f]",
    ]

    assert shard_for_nodeid(nodeids[0], 3) == shard_for_nodeid(nodeids[1], 3)


def test_nodeids_form_a_complete_pairwise_disjoint_partition():
    nodeids = [f"tests/test_{index}.py::test_case[random-value-{index}]" for index in range(3000)]
    shard_count = 4
    shards = [[nodeid for nodeid in nodeids if shard_for_nodeid(nodeid, shard_count) == shard_index] for shard_index in range(shard_count)]

    assert sorted(nodeid for shard in shards for nodeid in shard) == sorted(nodeids)
    assert all(set(shards[left]).isdisjoint(shards[right]) for left in range(shard_count) for right in range(left + 1, shard_count))
    assert max(map(len, shards)) - min(map(len, shards)) < 100


def test_shard_options_require_a_valid_index_and_count():
    assert validate_shard_options(None, None) is None
    assert validate_shard_options(1, 3) == (1, 3)

    for index, count in ((0, None), (None, 3), (-1, 3), (3, 3), (0, 0)):
        try:
            validate_shard_options(index, count)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Expected invalid shard options for index={index}, count={count}")


def test_collection_hook_keeps_only_assigned_items_and_reports_deselected():
    class Item:
        def __init__(self, nodeid: str):
            self.nodeid = nodeid

    class Hook:
        def __init__(self):
            self.deselected = []

        def pytest_deselected(self, *, items):
            self.deselected.extend(items)

    class Config:
        def __init__(self):
            self.hook = Hook()

        @staticmethod
        def getoption(name: str):
            return {"ci_shard_index": 2, "ci_shard_count": 3}[name]

    config = Config()
    items = [Item(f"tests/test_shard_{index}.py::test_case") for index in range(50)]
    expected = [item for item in items if shard_for_nodeid(item.nodeid, 3) == 2]
    deselected = [item for item in items if shard_for_nodeid(item.nodeid, 3) != 2]

    pytest_collection_modifyitems(session=None, config=config, items=items)

    assert items == expected
    assert config.hook.deselected == deselected
