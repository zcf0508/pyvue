from __future__ import annotations

from dataclasses import dataclass

import pytest

from Vue import (
    Ref,
    effect,
    is_ref,
    proxy_refs,
    reactive,
    ref,
    to_raw,
    to_ref,
    to_refs,
)


def test_ref_get_set_tracks() -> None:
    count = ref(1)
    seen: list[int] = []
    handle = effect(lambda: seen.append(count.value))

    count.value = 2
    count.value = 2
    assert seen == [1, 2]

    handle.stop()
    count.value = 3
    assert seen == [1, 2]


def test_is_ref_and_repr() -> None:
    count = ref(1)
    assert is_ref(count)
    assert not is_ref(1)
    assert repr(count) == "ref(1)"


def test_ref_wraps_mutable_value() -> None:
    @dataclass
    class State:
        count: int = 0

    state = ref(State())
    seen: list[int] = []
    handle = effect(lambda: seen.append(state.value.count))

    state.value.count = 4
    assert seen == [0, 4]

    handle.stop()


def test_to_ref_and_to_refs() -> None:
    state = reactive({"foo": 1, "bar": 2})
    foo_ref = to_ref(state, "foo")
    assert isinstance(foo_ref, Ref)
    assert foo_ref.value == 1

    foo_ref.value = 100
    assert state["foo"] == 100

    refs = to_refs(state)
    assert set(refs) == {"foo", "bar"}
    assert refs["foo"].value == 100
    assert refs["bar"].value == 2

    seen: list[int] = []
    handle = effect(lambda: seen.append(foo_ref.value))
    state["foo"] = 5
    assert seen == [100, 5]

    handle.stop()


def test_proxy_refs_unwraps_and_writes_through() -> None:
    state = reactive({"foo": ref(1), "bar": 2})
    view = proxy_refs(state)

    assert view["foo"] == 1
    assert view["bar"] == 2

    view["foo"] = 10
    assert state["foo"].value == 10
    view["bar"] = 20
    assert state["bar"] == 20

    seen: list[int] = []
    handle = effect(lambda: seen.append(view["foo"]))
    state["foo"].value = 11
    assert seen == [10, 11]

    handle.stop()


def test_to_raw_returns_underlying_value() -> None:
    raw = {"foo": 1}
    state = reactive(raw)
    assert to_raw(state) is raw
    assert to_raw(1) == 1
