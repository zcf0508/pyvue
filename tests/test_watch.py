from __future__ import annotations

from dataclasses import dataclass

from Vue import batch, computed, effect, reactive, ref, watch


def test_watch_ref_source_and_skip_unchanged() -> None:
    source = ref(1)
    seen: list[tuple[int, int | None]] = []
    handle = watch(source, lambda new, old: seen.append((new, old)))

    source.value = 2
    source.value = 2
    source.value = 3
    assert seen == [(2, 1), (3, 2)]

    handle.stop()
    source.value = 4
    assert seen == [(2, 1), (3, 2)]


def test_watch_getter_source() -> None:
    state = reactive({"foo": 1, "bar": 2})
    seen: list[tuple[int, int | None]] = []
    handle = watch(
        lambda: state["foo"], lambda new, old: seen.append((new, old))
    )

    state["bar"] = 20
    assert seen == []
    state["foo"] = 5
    assert seen == [(5, 1)]

    handle.stop()


def test_watch_immediate_and_cleanup_lifecycle() -> None:
    source = ref(1)
    events: list[tuple[object, ...]] = []

    def callback(new: int, old: int | None) -> object:
        events.append(("cb", new, old))

        def cleanup() -> None:
            events.append(("cleanup", new))

        return cleanup

    handle = watch(source, callback, immediate=True)  # type: ignore[arg-type]
    assert events == [("cb", 1, None)]

    source.value = 2
    assert events == [
        ("cb", 1, None),
        ("cleanup", 1),
        ("cb", 2, 1),
    ]

    source.value = 3
    handle.stop()
    assert events[-3:] == [
        ("cleanup", 2),
        ("cb", 3, 2),
        ("cleanup", 3),
    ]
    assert not handle.active


def test_watch_deep_dict_and_object() -> None:
    state = reactive({"nested": {"value": 1}})
    seen: list[int] = []
    handle = watch(state, lambda new, old: seen.append(new["nested"]["value"]))

    state["nested"]["value"] = 2
    assert seen == [2]

    handle.stop()

    @dataclass
    class Child:
        value: int = 1

    @dataclass
    class Parent:
        child: Child = None  # type: ignore[assignment]

    parent = reactive(Parent(child=Child()))
    parent_seen: list[int] = []
    parent_handle = watch(
        parent, lambda new, old: parent_seen.append(new.child.value)
    )
    parent.child.value = 2
    assert parent_seen == [2]

    parent_handle.stop()


def test_watch_deep_getter_and_list() -> None:
    state = reactive({"items": [1, 2]})
    seen: list[list[int]] = []
    handle = watch(
        lambda: state["items"],
        lambda new, old: seen.append(list(new)),
        deep=True,
    )

    state["items"].append(3)
    assert seen == [[1, 2, 3]]

    handle.stop()


def test_watch_flush_post_ordering() -> None:
    state = reactive({"foo": 1})
    order: list[tuple[object, ...]] = []
    sync_handle = effect(lambda: order.append(("sync", state["foo"])))
    post_handle = watch(
        lambda: state["foo"],
        lambda new, old: order.append(("post", new, old)),
        flush="post",
    )

    state["foo"] = 2
    assert order == [
        ("sync", 1),
        ("sync", 2),
        ("post", 2, 1),
    ]

    sync_handle.stop()
    post_handle.stop()


def test_watch_flush_post_coalesces_inside_batch() -> None:
    state = reactive({"foo": 1})
    seen: list[tuple[int, int | None]] = []
    handle = watch(
        lambda: state["foo"],
        lambda new, old: seen.append((new, old)),
        flush="post",
    )

    batch(
        lambda: (
            state.__setitem__("foo", 2),
            state.__setitem__("foo", 3),
        )
    )
    assert seen == [(3, 1)]

    handle.stop()


def test_multiple_watchers_are_independent() -> None:
    left = ref(1)
    right = ref(10)
    left_seen: list[int] = []
    right_seen: list[int] = []
    left_handle = watch(left, lambda new, old: left_seen.append(new))
    right_handle = watch(right, lambda new, old: right_seen.append(new))

    left.value = 2
    assert left_seen == [2]
    assert right_seen == []

    right.value = 20
    assert left_seen == [2]
    assert right_seen == [20]

    left_handle.stop()
    right_handle.stop()


def test_watch_computed_source() -> None:
    source = ref(1)
    double = computed(lambda: source.value * 2)
    seen: list[tuple[int, int | None]] = []
    handle = watch(double, lambda new, old: seen.append((new, old)))

    source.value = 2
    assert seen == [(4, 2)]

    handle.stop()


def test_watch_context_manager() -> None:
    source = ref(1)
    seen: list[int] = []
    with watch(source, lambda new, old: seen.append(new)) as handle:
        source.value = 2
        assert seen == [2]
    assert not handle.active

    source.value = 3
    assert seen == [2]
