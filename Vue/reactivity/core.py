from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from contextvars import ContextVar
from dataclasses import dataclass, field
from enum import Enum
from types import TracebackType
from typing import Any, Generic, TypeVar, cast

T = TypeVar("T")


class TriggerOp(Enum):
    SET = "set"
    ADD = "add"
    DELETE = "delete"


@dataclass
class _RuntimeState:
    batch_depth: int = 0
    trigger_depth: int = 0
    pending_effects: list[ReactiveEffect] = field(default_factory=list)
    pending_effect_set: set[ReactiveEffect] = field(default_factory=set)
    pending_jobs: list[Callable[[], None]] = field(default_factory=list)
    pending_job_set: set[Callable[[], None]] = field(default_factory=set)
    flushing: bool = False


_active_effect: ContextVar[ReactiveEffect | None] = ContextVar(
    "pyvue_active_effect", default=None
)
_runtime: ContextVar[_RuntimeState | None] = ContextVar("pyvue_runtime", default=None)


def get_active_effect() -> ReactiveEffect | None:
    return _active_effect.get()


def _get_state() -> _RuntimeState:
    state = _runtime.get()
    if state is None:
        state = _RuntimeState()
        _runtime.set(state)
    return state


def has_changed(old: object, new: object) -> bool:
    if old is new:
        return False
    if type(old) is not type(new):
        return True
    if isinstance(old, (dict, list, set)):
        return True
    if (
        isinstance(old, float)
        and isinstance(new, float)
        and math.isnan(old)
        and math.isnan(new)
    ):
        return False
    try:
        return bool(old != new)
    except Exception:
        return True


class Dep:
    __slots__ = ("subscribers",)

    def __init__(self) -> None:
        self.subscribers: set[ReactiveEffect] = set()

    def track(self) -> None:
        effect = _active_effect.get()
        if effect is None:
            return
        self.subscribers.add(effect)
        effect.deps.add(self)

    def trigger(self) -> None:
        trigger_deps((self,))


class ReactiveEffect:
    __slots__ = ("fn", "scheduler", "lazy", "active", "deps", "allow_recurse")

    def __init__(
        self,
        fn: Callable[[], Any],
        scheduler: Callable[[ReactiveEffect], None] | None = None,
        *,
        lazy: bool = False,
        allow_recurse: bool = False,
    ) -> None:
        self.fn = fn
        self.scheduler = scheduler
        self.lazy = lazy
        self.active = True
        self.deps: set[Dep] = set()
        self.allow_recurse = allow_recurse

    def run(self) -> Any:
        if not self.active:
            return self.fn()
        self._cleanup()
        previous = _active_effect.get()
        _active_effect.set(self)
        try:
            return self.fn()
        finally:
            _active_effect.set(previous)

    def _cleanup(self) -> None:
        for dep in self.deps:
            dep.subscribers.discard(self)
        self.deps.clear()

    def stop(self) -> None:
        if self.active:
            self._cleanup()
            self.active = False

    def trigger(self) -> None:
        if not self.active:
            return
        state = _get_state()
        if state.batch_depth > 0:
            if self not in state.pending_effect_set:
                state.pending_effect_set.add(self)
                state.pending_effects.append(self)
            return
        self._trigger_now()

    def _trigger_now(self) -> None:
        if self.scheduler is not None:
            self.scheduler(self)
        else:
            self.run()


def trigger_deps(deps: Iterable[Dep]) -> None:
    dep_list = list(dict.fromkeys(deps))
    if not dep_list or not any(dep.subscribers for dep in dep_list):
        return
    active = _active_effect.get()
    state = _get_state()
    state.trigger_depth += 1
    try:
        for dep in dep_list:
            for effect in list(dep.subscribers):
                if effect is active and not effect.allow_recurse:
                    continue
                effect.trigger()
    finally:
        state.trigger_depth -= 1
        if state.trigger_depth == 0 and state.batch_depth == 0:
            flush_jobs()


def queue_post_job(job: Callable[[], None]) -> None:
    state = _get_state()
    if job not in state.pending_job_set:
        state.pending_job_set.add(job)
        state.pending_jobs.append(job)
    if state.trigger_depth == 0 and state.batch_depth == 0:
        flush_jobs()


def flush_jobs() -> None:
    state = _get_state()
    if state.flushing:
        return
    state.flushing = True
    try:
        iterations = 0
        while state.pending_jobs:
            iterations += 1
            if iterations > 1000:
                raise RuntimeError("Maximum recursive update depth exceeded")
            jobs = state.pending_jobs
            state.pending_jobs = []
            state.pending_job_set.clear()
            for job in jobs:
                job()
    finally:
        state.flushing = False


def _flush_pending_effects(state: _RuntimeState) -> None:
    state.batch_depth += 1
    try:
        while state.pending_effects:
            effects = state.pending_effects
            state.pending_effects = []
            state.pending_effect_set.clear()
            for effect in effects:
                if effect.active:
                    effect._trigger_now()
    finally:
        state.batch_depth -= 1


def batch(fn: Callable[[], T]) -> T:
    state = _get_state()
    state.batch_depth += 1
    try:
        result = fn()
    except BaseException:
        state.batch_depth -= 1
        if state.batch_depth == 0:
            state.pending_effects.clear()
            state.pending_effect_set.clear()
        raise
    state.batch_depth -= 1
    if state.batch_depth == 0:
        _flush_pending_effects(state)
        if state.trigger_depth == 0:
            flush_jobs()
    return result


class EffectHandle(Generic[T]):
    __slots__ = ("_effect",)

    def __init__(self, effect: ReactiveEffect) -> None:
        self._effect = effect

    def __call__(self) -> T:
        return cast(T, self._effect.run())

    @property
    def active(self) -> bool:
        return self._effect.active

    def stop(self) -> None:
        self._effect.stop()

    def __enter__(self) -> EffectHandle[T]:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.stop()


def effect(
    fn: Callable[[], T],
    *,
    scheduler: Callable[[EffectHandle[T]], None] | None = None,
    lazy: bool = False,
) -> EffectHandle[T]:
    handle: EffectHandle[T] | None = None

    def schedule(_: ReactiveEffect) -> None:
        if scheduler is not None and handle is not None:
            scheduler(handle)

    reactive_effect = ReactiveEffect(
        fn, schedule if scheduler is not None else None, lazy=True
    )
    handle = EffectHandle(reactive_effect)
    if not lazy:
        handle()
    return handle
