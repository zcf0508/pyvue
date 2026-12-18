from __future__ import annotations

import pytest

from Vue import effect, reactive, readonly


def test_add_discard_and_iteration() -> None:
    state = reactive({1, 2})
    seen: list[list[int]] = []
    handle = effect(lambda: seen.append(sorted(state)))

    state.add(3)
    state.add(3)
    state.discard(1)
    state.discard(99)
    assert seen == [[1, 2], [1, 2, 3], [2, 3]]

    handle.stop()


def test_membership_tracks_item() -> None:
    state = reactive({1, 2})
    seen: list[bool] = []
    handle = effect(lambda: seen.append(1 in state))

    state.add(3)
    assert seen == [True]
    state.discard(1)
    assert seen == [True, False]

    handle.stop()


def test_update_and_set_operations() -> None:
    state = reactive({1, 2, 3, 4})
    seen: list[list[int]] = []
    handle = effect(lambda: seen.append(sorted(state)))

    state.update({4, 5})
    state.difference_update({1, 2})
    state.intersection_update({3, 4, 5})
    state.symmetric_difference_update({3, 6})
    assert list(state) == [4, 5, 6]
    assert seen == [
        [1, 2, 3, 4],
        [1, 2, 3, 4, 5],
        [3, 4, 5],
        [4, 5, 6],
    ]

    assert state.union({7}) == {4, 5, 6, 7}
    assert state.intersection({5, 6, 7}) == {5, 6}
    assert state.difference({4}) == {5, 6}
    assert state.symmetric_difference({6, 7}) == {4, 5, 7}
    assert state.issubset({4, 5, 6, 7})
    assert state.issuperset({4, 5})
    assert state.isdisjoint({1, 2})

    handle.stop()


def test_pop_remove_clear() -> None:
    state = reactive({1, 2})
    seen: list[int] = []
    handle = effect(lambda: seen.append(len(state)))

    state.remove(1)
    with pytest.raises(KeyError):
        state.remove(1)
    assert state.pop() == 2
    state.update({3, 4})
    state.clear()
    assert list(state) == []
    assert seen[0] == 2

    handle.stop()


def test_set_operators() -> None:
    state = reactive({1, 2})
    assert state | {3} == {1, 2, 3}
    assert state & {2, 3} == {2}
    assert state - {2} == {1}
    assert state ^ {2, 3} == {1, 3}
    state |= {3}
    assert set(state) == {1, 2, 3}
    state -= {1}
    assert set(state) == {2, 3}


def test_readonly_set_blocks_mutation() -> None:
    state = readonly({1, 2})
    seen: list[list[int]] = []
    handle = effect(lambda: seen.append(sorted(state)))

    with pytest.warns(UserWarning):
        state.add(3)  # type: ignore[attr-defined]
    with pytest.warns(UserWarning):
        state.discard(1)  # type: ignore[attr-defined]
    assert sorted(state) == [1, 2]
    assert seen == [[1, 2]]

    handle.stop()
