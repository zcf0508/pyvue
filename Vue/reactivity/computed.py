from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar, cast

from .core import Dep, ReactiveEffect
from .ref import Ref

T = TypeVar("T")

_UNSET = object()


class Computed(Ref[T]):
    __slots__ = ("_getter", "_setter", "_effect", "_dirty")

    def __init__(
        self,
        getter: Callable[[], T],
        setter: Callable[[T], None] | None = None,
    ) -> None:
        self._value: T = cast(T, _UNSET)
        self._dep = Dep()
        self._getter = getter
        self._setter = setter
        self._dirty = True
        self._effect = ReactiveEffect(self._compute, self._on_trigger, lazy=True)

    def _compute(self) -> T:
        value = self._getter()
        self._value = value
        self._dirty = False
        return value

    def _on_trigger(self, effect: ReactiveEffect) -> None:
        if not self._dirty:
            self._dirty = True
            self._dep.trigger()

    @property
    def value(self) -> T:
        self._dep.track()
        if self._dirty:
            value = cast(T, self._effect.run())
            self._value = value
            self._dirty = False
        return self._value

    @value.setter
    def value(self, new_value: T) -> None:
        if self._setter is None:
            raise AttributeError("computed value is read-only")
        self._setter(new_value)

    def __repr__(self) -> str:
        if self._dirty:
            return "computed(<dirty>)"
        return f"computed({self._value!r})"


def computed(
    getter: Callable[[], T],
    *,
    setter: Callable[[T], None] | None = None,
) -> Computed[T]:
    return Computed(getter, setter)
