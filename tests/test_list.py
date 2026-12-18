from __future__ import annotations

import pytest

from Vue import effect, reactive, readonly, shallow_reactive


def test_index_get_set_tracks_index() -> None:
    state = reactive([1, 2])
    seen: list[int] = []
    handle = effect(lambda: seen.append(state[0]))

    state[0] = 10
    state[0] = 10
    assert seen == [1, 10]

    handle.stop()


def test_negative_index_tracks_length() -> None:
    state = reactive([1, 2])
    seen: list[int] = []
    handle = effect(lambda: seen.append(state[-1]))

    state.append(3)
    assert seen == [2, 3]

    handle.stop()


def test_iteration_tracks_append_pop_and_shift() -> None:
    state = reactive(["foo", "bar"])
    seen: list[list[str]] = []
    handle = effect(lambda: seen.append(list(state)))

    state.append("baz")
    state.pop()
    state.insert(0, "first")
    assert seen == [
        ["foo", "bar"],
        ["foo", "bar", "baz"],
        ["foo", "bar"],
        ["first", "foo", "bar"],
    ]

    handle.stop()


def test_len_tracks_changes() -> None:
    state = reactive(["foo"])
    seen: list[int] = []
    handle = effect(lambda: seen.append(len(state)))

    state.append("bar")
    state.pop()
    assert seen == [1, 2, 1]

    handle.stop()


def test_extend_remove_clear() -> None:
    state = reactive([1, 2])
    seen: list[list[int]] = []
    handle = effect(lambda: seen.append(list(state)))

    state.extend([3, 4])
    state.remove(2)
    state.clear()
    assert seen == [
        [1, 2],
        [1, 2, 3, 4],
        [1, 3, 4],
        [],
    ]

    handle.stop()


def test_reverse_and_sort_trigger_updates() -> None:
    state = reactive([3, 1, 2])
    seen: list[list[int]] = []
    handle = effect(lambda: seen.append(list(state)))

    state.reverse()
    assert list(state) == [2, 1, 3]
    state.sort()
    assert list(state) == [1, 2, 3]
    state.sort(reverse=True)
    assert list(state) == [3, 2, 1]
    state.sort(key=lambda value: -value)
    assert list(state) == [3, 2, 1]

    assert seen[-1] == [3, 2, 1]
    assert len(seen) >= 5

    handle.stop()


def test_index_and_count_track_mutations() -> None:
    state = reactive([1, 2, 3, 1])
    index_seen: list[int] = []
    count_seen: list[int] = []
    handle_index = effect(lambda: index_seen.append(state.index(3)))
    handle_count = effect(lambda: count_seen.append(state.count(1)))

    state.insert(0, 3)
    assert index_seen == [2, 0]
    assert count_seen[-1] == 2
    state.append(1)
    assert count_seen[-1] == 3

    handle_index.stop()
    handle_count.stop()


def test_slice_access_and_mutation() -> None:
    state = reactive([1, 2, 3, 4])
    seen: list[list[int]] = []
    handle = effect(lambda: seen.append(state[1:3]))

    assert seen == [[2, 3]]
    state[1:3] = [20, 30, 40]
    assert seen[-1] == [20, 30]
    del state[0:2]
    assert list(state) == [30, 40, 4]

    handle.stop()


def test_shallow_list_does_not_wrap_items() -> None:
    state = shallow_reactive([{"foo": 1}])
    seen: list[int] = []
    handle = effect(lambda: seen.append(state[0]["foo"]))

    state[0]["foo"] = 2
    assert seen == [1]

    state[0] = {"foo": 3}
    assert seen == [1, 3]

    handle.stop()


def test_readonly_list_blocks_mutation() -> None:
    state = readonly([1, 2])
    seen: list[list[int]] = []
    handle = effect(lambda: seen.append(list(state)))

    with pytest.warns(UserWarning):
        state[0] = 10  # type: ignore[index]
    with pytest.warns(UserWarning):
        state.append(3)  # type: ignore[attr-defined]
    assert list(state) == [1, 2]
    assert seen == [[1, 2]]

    handle.stop()
