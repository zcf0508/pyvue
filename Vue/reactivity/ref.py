from __future__ import annotations

from collections.abc import Iterator, Mapping, MutableMapping
from typing import Any, Generic, TypeVar, TypeGuard, cast, overload

from .core import Dep, has_changed
from .proxy import _wrap

T = TypeVar("T")
K = TypeVar("K")
V = TypeVar("V")


class Ref(Generic[T]):
    __slots__ = ("_value", "_dep")

    __v_is_ref__ = True

    def __init__(self, value: T) -> None:
        self._value: T = _wrap(value, shallow=False, readonly=False)
        self._dep = Dep()

    @property
    def value(self) -> T:
        self._dep.track()
        return self._value

    @value.setter
    def value(self, new_value: T) -> None:
        wrapped = _wrap(new_value, shallow=False, readonly=False)
        if has_changed(self._value, wrapped):
            self._value = wrapped
            self._dep.trigger()

    def __repr__(self) -> str:
        return f"ref({self._value!r})"


class ToRef(Ref[V], Generic[K, V]):
    __slots__ = ("_source", "_key")

    def __init__(self, source: MutableMapping[K, V], key: K) -> None:
        self._source = source
        self._key = key

    @property
    def value(self) -> V:
        return self._source[self._key]

    @value.setter
    def value(self, new_value: V) -> None:
        self._source[self._key] = new_value

    def __repr__(self) -> str:
        return f"to_ref({self.value!r})"


def is_ref(value: object) -> TypeGuard[Ref[Any]]:
    return bool(getattr(value, "__v_is_ref__", False))


def ref(value: T) -> Ref[T]:
    return Ref(value)


def to_ref(source: MutableMapping[K, V], key: K) -> Ref[V]:
    return ToRef(source, key)


def to_refs(source: MutableMapping[K, V]) -> dict[K, Ref[V]]:
    return {key: to_ref(source, key) for key in source.keys()}


class ProxyRefs(MutableMapping[K, V]):
    __slots__ = ("_source",)

    def __init__(self, source: MutableMapping[K, Any]) -> None:
        self._source = source

    def __getitem__(self, key: K) -> V:
        value = self._source[key]
        if isinstance(value, Ref):
            return cast(V, value.value)
        return cast(V, value)

    def __setitem__(self, key: K, value: V) -> None:
        if key in self._source:
            current = self._source[key]
            if isinstance(current, Ref):
                current.value = value
                return
        self._source[key] = value

    def __delitem__(self, key: K) -> None:
        del self._source[key]

    def __iter__(self) -> Iterator[K]:
        return iter(self._source)

    def __len__(self) -> int:
        return len(self._source)


@overload
def proxy_refs(source: MutableMapping[K, Ref[V]]) -> ProxyRefs[K, V]: ...


@overload
def proxy_refs(source: MutableMapping[K, V]) -> ProxyRefs[K, V]: ...


def proxy_refs(source: MutableMapping[K, Any]) -> ProxyRefs[K, Any]:
    return ProxyRefs(source)
