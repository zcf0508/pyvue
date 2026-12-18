from __future__ import annotations

import pytest

from Vue import effect, reactive, readonly, shallow_reactive


def test_get_set_tracks_key() -> None:
    state = reactive({"foo": 1})
    seen: list[int] = []
    handle = effect(lambda: seen.append(state["foo"]))

    state["foo"] = 2
    state["foo"] = 2
    assert seen == [1, 2]

    handle.stop()
    state["foo"] = 3
    assert seen == [1, 2]


def test_iteration_tracks_add_and_delete() -> None:
    state = reactive({"foo": 1})
    keys: list[list[str]] = []
    handle = effect(lambda: keys.append(list(state)))

    state["bar"] = 2
    del state["bar"]
    state["foo"] = 10
    assert keys == [["foo"], ["foo", "bar"], ["foo"]]

    handle.stop()


def test_missing_key_lookup_is_tracked() -> None:
    state = reactive({})
    seen: list[object] = []
    handle = effect(lambda: seen.append(state.get("foo", "missing")))

    state["foo"] = 1
    assert seen == ["missing", 1]

    handle.stop()


def test_contains_tracks_key_not_iteration() -> None:
    state = reactive({"foo": 1})
    seen: list[bool] = []
    handle = effect(lambda: seen.append("foo" in state))

    state["bar"] = 2
    assert seen == [True]
    del state["foo"]
    assert seen == [True, False]

    handle.stop()


def test_items_keys_values_and_len() -> None:
    state = reactive({"foo": 1})
    seen: list[tuple[list[str], list[int], int]] = []
    handle = effect(
        lambda: seen.append(
            (
                list(state.keys()),
                list(state.values()),
                len(state),
            )
        )
    )

    state["bar"] = 2
    assert seen == [(["foo"], [1], 1), (["foo", "bar"], [1, 2], 2)]
    assert list(state.items()) == [("foo", 1), ("bar", 2)]

    handle.stop()


def test_setdefault_returns_reactive_child() -> None:
    state = reactive({"foo": 1})
    runs = 0

    def track() -> None:
        nonlocal runs
        runs += 1
        for key in state:
            key

    handle = effect(track)
    assert runs == 1

    state.setdefault("baz", []).append(1)
    assert runs == 2
    assert state["baz"] == [1]

    handle.stop()


def test_update_and_pop_and_clear() -> None:
    state = reactive({"foo": 1})
    seen: list[list[str]] = []
    handle = effect(lambda: seen.append(sorted(state)))

    state.update({"bar": 2})
    assert state.pop("bar") == 2
    with pytest.raises(KeyError):
        state.pop("bar")
    assert state.pop("bar", "default") == "default"

    state["baz"] = 3
    assert state.popitem() == ("baz", 3)
    state.clear()
    assert list(state) == []
    assert seen == [
        ["foo"],
        ["bar", "foo"],
        ["foo"],
        ["baz", "foo"],
        ["foo"],
        [],
    ]

    handle.stop()


def test_nested_dict_is_reactive() -> None:
    state = reactive({"foo": {"bar": 1}})
    seen: list[int] = []
    handle = effect(lambda: seen.append(state["foo"]["bar"]))

    state["foo"]["bar"] += 1
    assert seen == [1, 2]

    handle.stop()


def test_shallow_reactive_does_not_wrap_children() -> None:
    state = shallow_reactive({"foo": {"bar": 1}})
    seen: list[int] = []
    handle = effect(lambda: seen.append(state["foo"]["bar"]))

    state["foo"]["bar"] = 2
    assert seen == [1]

    state["foo"] = {"bar": 3}
    assert seen == [1, 3]

    handle.stop()


def test_readonly_blocks_mutation_and_warns() -> None:
    state = readonly({"foo": {"bar": 1}})
    seen: list[int] = []
    handle = effect(lambda: seen.append(state["foo"]["bar"]))

    with pytest.warns(UserWarning):
        state["foo"]["bar"] = 2  # type: ignore[index]
    with pytest.warns(UserWarning):
        state["other"] = 1  # type: ignore[index]
    assert state["foo"]["bar"] == 1
    assert seen == [1]

    handle.stop()


def test_readonly_tracks_underlying_reactive_changes() -> None:
    raw = {"foo": 1}
    state = reactive(raw)
    view = readonly(raw)
    seen: list[int] = []
    handle = effect(lambda: seen.append(view["foo"]))

    state["foo"] = 2
    assert seen == [1, 2]

    handle.stop()


def test_dict_equality_with_raw_dict() -> None:
    state = reactive({"foo": 1})
    assert state == {"foo": 1}
    assert state != {"foo": 2}
