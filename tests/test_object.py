from __future__ import annotations

from dataclasses import dataclass

import pytest

from Vue import effect, reactive, readonly, shallow_reactive


@dataclass
class Counter:
    count: int = 0

    def increment(self) -> None:
        self.count += 1

    @property
    def double(self) -> int:
        return self.count * 2


@dataclass
class Child:
    name: str = "child"


@dataclass
class Parent:
    child: Child = None  # type: ignore[assignment]
    label: str = "parent"


def make_parent() -> Parent:
    return Parent(child=Child())


class Dynamic:
    def __init__(self) -> None:
        self.foo = 1


class Slotty:
    __slots__ = ("value",)

    def __init__(self, value: int = 1) -> None:
        self.value = value


def test_attribute_get_set_tracks() -> None:
    state = reactive(Counter())
    seen: list[int] = []
    handle = effect(lambda: seen.append(state.count))

    state.count += 1
    state.count = 1
    assert seen == [0, 1]

    handle.stop()


def test_method_bound_to_proxy_tracks_and_triggers() -> None:
    state = reactive(Counter())
    seen: list[int] = []
    handle = effect(lambda: seen.append(state.count))

    state.increment()
    state.increment()
    assert state.count == 2
    assert seen == [0, 1, 2]

    handle.stop()


def test_property_tracks_inner_attribute() -> None:
    state = reactive(Counter())
    seen: list[int] = []
    handle = effect(lambda: seen.append(state.double))

    state.count = 3
    assert seen == [0, 6]

    handle.stop()


def test_property_setter_runs_through_proxy() -> None:
    @dataclass
    class Box:
        raw: int = 0

        @property
        def value(self) -> int:
            return self.raw

        @value.setter
        def value(self, new_value: int) -> None:
            self.raw = new_value

    state = reactive(Box())
    seen: list[int] = []
    handle = effect(lambda: seen.append(state.value))

    state.value = 5
    assert seen == [0, 5]
    assert state.raw == 5

    handle.stop()


def test_nested_object_is_reactive() -> None:
    state = reactive(make_parent())
    seen: list[str] = []
    handle = effect(lambda: seen.append(state.child.name))

    state.child.name = "updated"
    assert seen == ["child", "updated"]

    handle.stop()


def test_missing_attribute_lookup_is_tracked() -> None:
    state = reactive(Dynamic())
    seen: list[object] = []
    handle = effect(lambda: seen.append(getattr(state, "bar", None)))

    state.bar = 2  # type: ignore[attr-defined]
    assert seen == [None, 2]

    del state.bar  # type: ignore[attr-defined]
    assert seen == [None, 2, None]

    handle.stop()


def test_deleting_attribute_triggers() -> None:
    state = reactive(Dynamic())
    seen: list[object] = []
    handle = effect(lambda: seen.append(getattr(state, "foo", None)))

    del state.foo  # type: ignore[attr-defined]
    assert seen == [1, None]

    handle.stop()


def test_slots_object_is_reactive() -> None:
    state = reactive(Slotty())
    seen: list[int] = []
    handle = effect(lambda: seen.append(state.value))

    state.value = 9
    assert seen == [1, 9]

    handle.stop()


def test_shallow_object_does_not_wrap_children() -> None:
    state = shallow_reactive(make_parent())
    seen: list[str] = []
    handle = effect(lambda: seen.append(state.child.name))

    state.child.name = "updated"
    assert seen == ["child"]

    state.child = Child(name="replaced")
    assert seen == ["child", "replaced"]

    handle.stop()


def test_readonly_object_blocks_mutation() -> None:
    state = readonly(Counter())
    seen: list[int] = []
    handle = effect(lambda: seen.append(state.count))

    with pytest.warns(UserWarning):
        state.count = 5
    assert state.count == 0
    assert seen == [0]

    handle.stop()


def test_object_equality_and_hash() -> None:
    raw = Counter(1)
    state = reactive(raw)
    assert state == Counter(1)
    with pytest.raises(TypeError):
        hash(state)

    class Hashable:
        def __init__(self, value: int) -> None:
            self.value = value

        def __eq__(self, other: object) -> bool:
            return isinstance(other, Hashable) and self.value == other.value

        def __hash__(self) -> int:
            return hash(self.value)

    hashable = reactive(Hashable(1))
    assert hashable == Hashable(1)
    assert hash(hashable) == hash(Hashable(1))
