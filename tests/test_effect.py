from __future__ import annotations

import pytest

from Vue import batch, effect, reactive, ref


def test_effect_runs_immediately_and_on_change() -> None:
    state = reactive({"foo": 1})
    seen: list[int] = []
    handle = effect(lambda: seen.append(state["foo"]))

    assert seen == [1]
    state["foo"] = 2
    assert seen == [1, 2]

    handle.stop()
    state["foo"] = 3
    assert seen == [1, 2]


def test_effect_cleanup_removes_stale_dependencies() -> None:
    flag = ref(True)
    left = ref(1)
    right = ref(2)
    runs: list[str] = []

    def run() -> None:
        runs.append("run")
        if flag.value:
            left.value
        else:
            right.value

    handle = effect(run)
    assert len(runs) == 1

    flag.value = False
    assert len(runs) == 2

    left.value = 10
    assert len(runs) == 2

    right.value = 20
    assert len(runs) == 3

    handle.stop()


def test_self_mutation_does_not_recurse() -> None:
    state = reactive({"foo": 1})
    runs: list[int] = []

    def run() -> None:
        state["foo"] += 1
        runs.append(state["foo"])

    handle = effect(run)
    assert runs == [2]
    assert state["foo"] == 2

    handle.stop()


def test_nested_effect_restores_active_effect() -> None:
    outer_value = ref(0)
    inner_value = ref(0)
    outer_runs = 0
    inner_runs = 0

    def inner() -> None:
        nonlocal inner_runs
        inner_runs += 1
        inner_value.value

    inner_handle = effect(inner)

    def outer() -> None:
        nonlocal outer_runs
        outer_runs += 1
        outer_value.value
        inner_handle()
        outer_value.value

    outer_handle = effect(outer)
    assert outer_runs == 1
    assert inner_runs == 2

    inner_value.value = 1
    assert inner_runs == 3
    assert outer_runs == 1

    outer_value.value = 1
    assert outer_runs == 2

    outer_handle.stop()
    inner_handle.stop()


def test_effect_scheduler_receives_handle() -> None:
    state = reactive({"foo": 1})
    scheduled: list[int] = []
    runs: list[int] = []

    def scheduler(handle: object) -> None:
        scheduled.append(state["foo"])
        handle()  # type: ignore[operator]

    handle = effect(lambda: runs.append(state["foo"]), scheduler=scheduler)  # type: ignore[arg-type]
    assert runs == [1]

    state["foo"] = 2
    assert scheduled == [2]
    assert runs == [1, 2]

    handle.stop()


def test_effect_decorator_and_context_manager() -> None:
    state = reactive({"foo": 1})
    seen: list[int] = []

    @effect
    def track() -> None:
        seen.append(state["foo"])

    assert seen == [1]
    track()
    assert seen == [1, 1]
    state["foo"] = 2
    assert seen == [1, 1, 2]

    with track as handle:
        assert handle.active
    state["foo"] = 3
    assert seen == [1, 1, 2]


def test_batch_coalesces_effect_runs() -> None:
    state = reactive({"foo": 1, "bar": 2})
    seen: list[tuple[int, int]] = []
    handle = effect(lambda: seen.append((state["foo"], state["bar"])))

    result = batch(
        lambda: (
            state.__setitem__("foo", 10),
            state.__setitem__("bar", 20),
        )
    )
    assert result == (None, None)
    assert seen == [(1, 2), (10, 20)]

    with pytest.raises(RuntimeError):
        batch(lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    assert seen == [(1, 2), (10, 20)]

    state["foo"] = 11
    assert seen == [(1, 2), (10, 20), (11, 20)]

    handle.stop()
