from __future__ import annotations

import pytest

from Vue import computed, effect, is_ref, ref


def test_computed_is_lazy_and_cached() -> None:
    source = ref(2)
    calls = 0

    def getter() -> int:
        nonlocal calls
        calls += 1
        return source.value * 2

    double = computed(getter)
    assert calls == 0

    assert double.value == 4
    assert double.value == 4
    assert calls == 1

    source.value = 3
    assert calls == 1
    assert double.value == 6
    assert calls == 2


def test_computed_updates_effect_dependents() -> None:
    source = ref(1)
    double = computed(lambda: source.value * 2)
    seen: list[int] = []
    handle = effect(lambda: seen.append(double.value))

    source.value = 2
    source.value = 2
    source.value = 3
    assert seen == [2, 4, 6]

    handle.stop()


def test_multiple_computed_instances_are_independent() -> None:
    left = ref(1)
    right = ref(10)
    left_double = computed(lambda: left.value * 2)
    right_double = computed(lambda: right.value * 2)

    left_seen: list[int] = []
    right_seen: list[int] = []
    left_handle = effect(lambda: left_seen.append(left_double.value))
    right_handle = effect(lambda: right_seen.append(right_double.value))

    left.value = 2
    right.value = 20
    assert left_seen == [2, 4]
    assert right_seen == [20, 40]

    left_handle.stop()
    right_handle.stop()


def test_chained_computed() -> None:
    source = ref(1)
    double = computed(lambda: source.value * 2)
    quadruple = computed(lambda: double.value * 2)
    seen: list[int] = []
    handle = effect(lambda: seen.append(quadruple.value))

    source.value = 5
    assert seen == [4, 20]

    handle.stop()


def test_computed_setter_and_readonly() -> None:
    source = ref(2)
    double = computed(
        lambda: source.value * 2,
        setter=lambda value: setattr(source, "value", value // 2),
    )
    assert double.value == 4
    double.value = 10
    assert source.value == 5
    assert double.value == 10

    readonly_computed = computed(lambda: source.value)
    with pytest.raises(AttributeError):
        readonly_computed.value = 1


def test_computed_is_ref_like() -> None:
    source = ref(1)
    double = computed(lambda: source.value * 2)
    assert is_ref(double)


def test_computed_recomputes_when_branch_changes() -> None:
    flag = ref(True)
    left = ref(1)
    right = ref(10)
    calls = 0

    def getter() -> int:
        nonlocal calls
        calls += 1
        return left.value if flag.value else right.value

    value = computed(getter)
    assert value.value == 1
    assert calls == 1

    left.value = 2
    assert value.value == 2
    assert calls == 2

    flag.value = False
    assert value.value == 10
    assert calls == 3

    left.value = 3
    assert value.value == 10
    assert calls == 3
