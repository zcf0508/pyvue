from __future__ import annotations

from collections.abc import Callable
from types import TracebackType
from typing import Any, Literal, TypeVar, overload

from .computed import Computed
from .core import ReactiveEffect, has_changed, queue_post_job
from .proxy import (
    ReactiveDict,
    ReactiveList,
    ReactiveObject,
    ReactiveSet,
    to_raw,
)
from .ref import Ref

T = TypeVar("T")

Cleanup = Callable[[], None]
WatchCallback = Callable[[T, T | None], Cleanup | None]
FlushMode = Literal["sync", "post"]

_UNSET = object()


def _traverse(value: Any, seen: set[int]) -> None:
    if value is None:
        return
    if isinstance(
        value,
        (
            int,
            float,
            complex,
            bool,
            str,
            bytes,
            bytearray,
            range,
            frozenset,
        ),
    ):
        return
    if callable(value):
        return
    raw_id = id(to_raw(value))
    if raw_id in seen:
        return
    seen.add(raw_id)

    if isinstance(value, ReactiveDict):
        for key in list(value.keys()):
            _traverse(value[key], seen)
    elif isinstance(value, ReactiveList):
        for item in list(value):
            _traverse(item, seen)
    elif isinstance(value, ReactiveSet):
        for item in list(value):
            _traverse(item, seen)
    elif isinstance(value, ReactiveObject):
        raw = to_raw(value)
        names: list[str] = []
        raw_dict = getattr(raw, "__dict__", None)
        if isinstance(raw_dict, dict):
            names.extend(raw_dict.keys())
        for base in type(raw).__mro__:
            slots = getattr(base, "__slots__", ())
            if isinstance(slots, str):
                slots = (slots,)
            for slot in slots:
                if slot in ("__dict__", "__weakref__"):
                    continue
                if slot not in names and hasattr(raw, slot):
                    names.append(slot)
        for name in names:
            try:
                _traverse(getattr(value, name), seen)
            except AttributeError:
                continue
    elif isinstance(value, dict):
        for key in list(value):
            _traverse(value[key], seen)
    elif isinstance(value, (list, set)):
        for item in list(value):
            _traverse(item, seen)
    elif isinstance(value, tuple):
        for item in value:
            _traverse(item, seen)


class WatchHandle:
    __slots__ = ("_effect", "_stop_hook", "_stopped")

    def __init__(self, effect: ReactiveEffect, stop_hook: Cleanup) -> None:
        self._effect = effect
        self._stop_hook = stop_hook
        self._stopped = False

    @property
    def active(self) -> bool:
        return not self._stopped and self._effect.active

    def stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        self._stop_hook()
        self._effect.stop()

    def __enter__(self) -> WatchHandle:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.stop()


@overload
def watch(
    source: Ref[T] | Computed[T],
    callback: WatchCallback[T],
    *,
    immediate: bool = False,
    deep: bool = False,
    flush: FlushMode = "sync",
) -> WatchHandle: ...


@overload
def watch(
    source: Callable[[], T],
    callback: WatchCallback[T],
    *,
    immediate: bool = False,
    deep: bool = False,
    flush: FlushMode = "sync",
) -> WatchHandle: ...


@overload
def watch(
    source: T,
    callback: WatchCallback[T],
    *,
    immediate: bool = False,
    deep: bool = True,
    flush: FlushMode = "sync",
) -> WatchHandle: ...


def watch(
    source: Any,
    callback: Callable[[Any, Any | None], Cleanup | None],
    *,
    immediate: bool = False,
    deep: bool = False,
    flush: FlushMode = "sync",
) -> WatchHandle:
    if isinstance(source, Ref):
        base_getter: Callable[[], Any] = lambda: source.value
    elif callable(source):
        base_getter = source
    else:
        deep = True

        def base_getter() -> Any:
            return source

    if deep:

        def getter() -> Any:
            value = base_getter()
            _traverse(value, set())
            return value

    else:
        getter = base_getter

    old_value: Any = _UNSET
    cleanup: Cleanup | None = None
    stopped = False

    def run_cleanup() -> None:
        nonlocal cleanup
        if cleanup is not None:
            current = cleanup
            cleanup = None
            current()

    effect_ref: ReactiveEffect

    def job() -> None:
        nonlocal old_value, cleanup
        if stopped:
            return
        new_value = effect_ref.run()
        if deep or old_value is _UNSET or has_changed(old_value, new_value):
            run_cleanup()
            result = callback(
                new_value, None if old_value is _UNSET else old_value
            )
            if callable(result):
                cleanup = result
            old_value = new_value

    def scheduler(_: ReactiveEffect) -> None:
        if flush == "post":
            queue_post_job(job)
        else:
            job()

    effect_ref = ReactiveEffect(getter, scheduler, lazy=True)
    old_value = effect_ref.run()
    if immediate:
        result = callback(old_value, None)
        if callable(result):
            cleanup = result

    def stop_hook() -> None:
        nonlocal stopped
        stopped = True
        run_cleanup()

    return WatchHandle(effect_ref, stop_hook)
