from __future__ import annotations

import types
import warnings
from collections.abc import (
    Callable,
    Iterable,
    Iterator,
    Mapping,
    MutableMapping,
    MutableSequence,
    MutableSet,
    Sequence,
)
from enum import Enum
from typing import AbstractSet, Any, Generic, TypeVar, cast, overload

from .core import Dep, TriggerOp, get_active_effect, has_changed, trigger_deps

T = TypeVar("T")
K = TypeVar("K")
V = TypeVar("V")
U = TypeVar("U")

_ITERATE_KEY = object()
_MISSING = object()

_target_deps: dict[int, dict[Any, Dep]] = {}
_target_refs: dict[int, object] = {}


def _get_dep(raw: object, key: Any) -> Dep:
    raw_id = id(raw)
    deps = _target_deps.get(raw_id)
    if deps is None:
        deps = {}
        _target_deps[raw_id] = deps
        _target_refs[raw_id] = raw
    dep = deps.get(key)
    if dep is None:
        dep = Dep()
        deps[key] = dep
    return dep


def _track(raw: object, key: Any) -> None:
    if get_active_effect() is None:
        return
    _get_dep(raw, key).track()


def _collect_deps(raw: object, keys: Iterable[Any], op: TriggerOp) -> list[Dep]:
    deps_map = _target_deps.get(id(raw))
    if not deps_map:
        return []
    result: list[Dep] = []
    for key in keys:
        dep = deps_map.get(key)
        if dep is not None:
            result.append(dep)
    if op in (TriggerOp.ADD, TriggerOp.DELETE):
        iter_dep = deps_map.get(_ITERATE_KEY)
        if iter_dep is not None:
            result.append(iter_dep)
    return result


def _trigger(raw: object, key: Any, op: TriggerOp) -> None:
    deps = _collect_deps(raw, (key,), op)
    if deps:
        trigger_deps(deps)


def _trigger_keys(raw: object, keys: Iterable[Any], op: TriggerOp) -> None:
    deps = _collect_deps(raw, keys, op)
    if deps:
        trigger_deps(deps)


class _ProxyBase:
    __slots__ = ()


def to_raw(value: T) -> T:
    if isinstance(value, _ProxyBase):
        return cast(T, object.__getattribute__(value, "_raw"))
    return value


def is_reactive(value: object) -> bool:
    return isinstance(value, _ProxyBase)


def _is_wrappable(value: object) -> bool:
    if isinstance(value, _ProxyBase) or value is None:
        return False
    if getattr(value, "__v_is_ref__", False):
        return False
    if isinstance(value, (dict, list, set)):
        return True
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
            tuple,
            frozenset,
            range,
            type,
            Enum,
            types.FunctionType,
            types.BuiltinFunctionType,
            types.MethodType,
            types.BuiltinMethodType,
            types.ModuleType,
        ),
    ):
        return False
    cls = type(value)
    if cls.__module__.startswith(("PyQt6", "PySide6", "shiboken6")):
        return False
    if hasattr(value, "__dict__"):
        return True
    for base in cls.__mro__:
        if base is object:
            continue
        slots = getattr(base, "__slots__", ())
        if isinstance(slots, str):
            slots = (slots,)
        if slots:
            return True
    return False


def _create_proxy(raw: Any, *, shallow: bool, readonly: bool) -> Any:
    if isinstance(raw, dict):
        return ReactiveDict(raw, shallow=shallow, readonly=readonly)
    if isinstance(raw, list):
        return ReactiveList(raw, shallow=shallow, readonly=readonly)
    if isinstance(raw, set):
        return ReactiveSet(raw, shallow=shallow, readonly=readonly)
    return ReactiveObject(raw, shallow=shallow, readonly=readonly)


def _wrap(value: T, *, shallow: bool, readonly: bool) -> T:
    if shallow:
        return value
    if isinstance(value, _ProxyBase):
        if readonly and not object.__getattribute__(value, "_is_readonly"):
            raw = object.__getattribute__(value, "_raw")
            return cast(T, _create_proxy(raw, shallow=False, readonly=True))
        return value
    if not _is_wrappable(value):
        return value
    return cast(T, _create_proxy(value, shallow=False, readonly=readonly))


def _warn_readonly(kind: str, action: str) -> None:
    warnings.warn(
        f"Cannot {action} a readonly reactive {kind}",
        stacklevel=3,
    )


def _get_descriptor(cls: type[Any], name: str) -> Any:
    for base in cls.__mro__:
        if name in base.__dict__:
            return base.__dict__[name]
    return None


class ReactiveDict(_ProxyBase, MutableMapping[K, V]):
    __slots__ = ("_raw", "_is_shallow", "_is_readonly")

    _raw: dict[K, V]
    _is_shallow: bool
    _is_readonly: bool

    def __init__(
        self, raw: dict[K, V], *, shallow: bool = False, readonly: bool = False
    ) -> None:
        object.__setattr__(self, "_raw", raw)
        object.__setattr__(self, "_is_shallow", shallow)
        object.__setattr__(self, "_is_readonly", readonly)

    def _wrap(self, value: V) -> V:
        return _wrap(value, shallow=self._is_shallow, readonly=self._is_readonly)

    def __getitem__(self, key: K) -> V:
        _track(self._raw, key)
        return self._wrap(self._raw[key])

    def __setitem__(self, key: K, value: V) -> None:
        if self._is_readonly:
            _warn_readonly("dict", f"set key {key!r} on")
            return
        raw = self._raw
        had_key = key in raw
        if had_key:
            old_value = raw[key]
            new_value = to_raw(value)
            if not has_changed(old_value, new_value):
                return
            raw[key] = new_value
            _trigger(raw, key, TriggerOp.SET)
        else:
            raw[key] = to_raw(value)
            _trigger(raw, key, TriggerOp.ADD)

    def __delitem__(self, key: K) -> None:
        if self._is_readonly:
            _warn_readonly("dict", f"delete key {key!r} from")
            return
        if key not in self._raw:
            raise KeyError(key)
        del self._raw[key]
        _trigger(self._raw, key, TriggerOp.DELETE)

    def __iter__(self) -> Iterator[K]:
        _track(self._raw, _ITERATE_KEY)
        return iter(self._raw)

    def __len__(self) -> int:
        _track(self._raw, _ITERATE_KEY)
        return len(self._raw)

    def __contains__(self, key: object) -> bool:
        _track(self._raw, key)
        return key in self._raw

    @overload
    def get(self, key: K) -> V | None: ...

    @overload
    def get(self, key: K, default: V) -> V: ...

    @overload
    def get(self, key: K, default: T) -> V | T: ...

    def get(self, key: K, default: Any = None) -> Any:
        _track(self._raw, key)
        if key in self._raw:
            return self._wrap(self._raw[key])
        return default

    @overload
    def setdefault(self, key: K, default: V) -> V: ...

    @overload
    def setdefault(self, key: K) -> V | None: ...

    def setdefault(self, key: K, default: Any = None) -> Any:
        if key in self._raw:
            _track(self._raw, key)
            return self._wrap(self._raw[key])
        if self._is_readonly:
            _warn_readonly("dict", f"set key {key!r} on")
            return default
        new_value = to_raw(default)
        self._raw[key] = new_value
        _trigger(self._raw, key, TriggerOp.ADD)
        return self._wrap(new_value)

    @overload
    def pop(self, key: K) -> V: ...

    @overload
    def pop(self, key: K, default: V) -> V: ...

    @overload
    def pop(self, key: K, default: T) -> V | T: ...

    def pop(self, key: K, default: Any = _MISSING) -> Any:
        if self._is_readonly:
            _warn_readonly("dict", f"pop key {key!r} from")
            return None if default is _MISSING else default
        if key in self._raw:
            _track(self._raw, key)
            value = self._wrap(self._raw.pop(key))
            _trigger(self._raw, key, TriggerOp.DELETE)
            return value
        if default is _MISSING:
            raise KeyError(key)
        return default

    def popitem(self) -> tuple[K, V]:
        if not self._raw:
            raise KeyError("popitem(): dictionary is empty")
        key = list(self._raw.keys())[-1]
        value = self._wrap(self._raw[key])
        if self._is_readonly:
            _warn_readonly("dict", "pop an item from")
            return key, value
        del self._raw[key]
        _trigger(self._raw, key, TriggerOp.DELETE)
        return key, value

    def clear(self) -> None:
        if self._is_readonly:
            _warn_readonly("dict", "clear")
            return
        if not self._raw:
            return
        keys = list(self._raw.keys())
        self._raw.clear()
        _trigger_keys(self._raw, keys, TriggerOp.DELETE)

    def copy(self) -> dict[K, V]:
        return {key: self._wrap(value) for key, value in self._raw.items()}

    def __repr__(self) -> str:
        return f"reactive({self._raw!r})"

    def __eq__(self, other: object) -> bool:
        return self._raw == to_raw(other)


class ReactiveList(_ProxyBase, MutableSequence[T]):
    __slots__ = ("_raw", "_is_shallow", "_is_readonly")

    _raw: list[T]
    _is_shallow: bool
    _is_readonly: bool

    def __init__(
        self, raw: list[T], *, shallow: bool = False, readonly: bool = False
    ) -> None:
        object.__setattr__(self, "_raw", raw)
        object.__setattr__(self, "_is_shallow", shallow)
        object.__setattr__(self, "_is_readonly", readonly)

    def _wrap(self, value: T) -> T:
        return _wrap(value, shallow=self._is_shallow, readonly=self._is_readonly)

    @overload
    def __getitem__(self, index: int) -> T: ...

    @overload
    def __getitem__(self, index: slice) -> list[T]: ...

    def __getitem__(self, index: int | slice) -> T | list[T]:
        if isinstance(index, slice):
            _track(self._raw, _ITERATE_KEY)
            return [self._wrap(item) for item in self._raw[index]]
        normalized = index if index >= 0 else len(self._raw) + index
        if index < 0:
            _track(self._raw, _ITERATE_KEY)
        _track(self._raw, normalized)
        if normalized < 0 or normalized >= len(self._raw):
            raise IndexError("list index out of range")
        return self._wrap(self._raw[normalized])

    @overload
    def __setitem__(self, index: int, value: T) -> None: ...

    @overload
    def __setitem__(self, index: slice, value: Iterable[T]) -> None: ...

    def __setitem__(self, index: int | slice, value: T | Iterable[T]) -> None:
        if self._is_readonly:
            _warn_readonly("list", "set an item on")
            return
        raw = self._raw
        if isinstance(index, slice):
            old_len = len(raw)
            new_items = [to_raw(item) for item in cast(Iterable[T], value)]
            raw[index] = new_items
            _trigger_keys(
                raw,
                [*range(max(old_len, len(raw))), _ITERATE_KEY],
                TriggerOp.SET,
            )
            return
        normalized = index if index >= 0 else len(raw) + index
        if normalized < 0 or normalized >= len(raw):
            raise IndexError("list assignment index out of range")
        old_value = raw[normalized]
        new_value = to_raw(cast(T, value))
        if not has_changed(old_value, new_value):
            return
        raw[normalized] = new_value
        _trigger_keys(raw, (normalized, _ITERATE_KEY), TriggerOp.SET)

    def __delitem__(self, index: int | slice) -> None:
        if self._is_readonly:
            _warn_readonly("list", "delete an item from")
            return
        raw = self._raw
        if isinstance(index, slice):
            old_len = len(raw)
            del raw[index]
            _trigger_keys(
                raw,
                [*range(max(old_len, len(raw))), _ITERATE_KEY],
                TriggerOp.DELETE,
            )
            return
        normalized = index if index >= 0 else len(raw) + index
        if normalized < 0 or normalized >= len(raw):
            raise IndexError("list assignment index out of range")
        old_len = len(raw)
        del raw[normalized]
        _trigger_keys(
            raw,
            [*range(normalized, old_len), _ITERATE_KEY],
            TriggerOp.DELETE,
        )

    def __len__(self) -> int:
        _track(self._raw, _ITERATE_KEY)
        return len(self._raw)

    def __iter__(self) -> Iterator[T]:
        _track(self._raw, _ITERATE_KEY)
        return (self._wrap(item) for item in self._raw)

    def __contains__(self, value: object) -> bool:
        _track(self._raw, _ITERATE_KEY)
        return to_raw(value) in self._raw

    def insert(self, index: int, value: T) -> None:
        if self._is_readonly:
            _warn_readonly("list", "insert into")
            return
        raw = self._raw
        old_len = len(raw)
        raw.insert(index, to_raw(value))
        position = index if index >= 0 else old_len + index
        position = max(0, min(position, old_len))
        _trigger_keys(
            raw,
            [*range(position, len(raw)), _ITERATE_KEY],
            TriggerOp.ADD,
        )

    def append(self, value: T) -> None:
        if self._is_readonly:
            _warn_readonly("list", "append to")
            return
        raw = self._raw
        raw.append(to_raw(value))
        _trigger_keys(raw, (len(raw) - 1, _ITERATE_KEY), TriggerOp.ADD)

    def extend(self, values: Iterable[T]) -> None:
        if self._is_readonly:
            _warn_readonly("list", "extend")
            return
        new_items = [to_raw(value) for value in values]
        if not new_items:
            return
        raw = self._raw
        old_len = len(raw)
        raw.extend(new_items)
        _trigger_keys(
            raw,
            [*range(old_len, len(raw)), _ITERATE_KEY],
            TriggerOp.ADD,
        )

    def pop(self, index: int = -1) -> T:
        if self._is_readonly:
            _warn_readonly("list", "pop from")
            raise TypeError("Cannot pop from a readonly reactive list")
        raw = self._raw
        if not raw:
            raise IndexError("pop from empty list")
        normalized = index if index >= 0 else len(raw) + index
        if normalized < 0 or normalized >= len(raw):
            raise IndexError("pop index out of range")
        old_len = len(raw)
        value = self._wrap(raw.pop(normalized))
        _trigger_keys(
            raw,
            [*range(normalized, old_len), _ITERATE_KEY],
            TriggerOp.DELETE,
        )
        return value

    def remove(self, value: T) -> None:
        if self._is_readonly:
            _warn_readonly("list", "remove from")
            return
        raw = self._raw
        index = raw.index(to_raw(value))
        old_len = len(raw)
        del raw[index]
        _trigger_keys(
            raw,
            [*range(index, old_len), _ITERATE_KEY],
            TriggerOp.DELETE,
        )

    def clear(self) -> None:
        if self._is_readonly:
            _warn_readonly("list", "clear")
            return
        raw = self._raw
        if not raw:
            return
        old_len = len(raw)
        raw.clear()
        _trigger_keys(
            raw,
            [*range(old_len), _ITERATE_KEY],
            TriggerOp.DELETE,
        )

    def reverse(self) -> None:
        if self._is_readonly:
            _warn_readonly("list", "reverse")
            return
        raw = self._raw
        raw.reverse()
        _trigger_keys(
            raw,
            [*range(len(raw)), _ITERATE_KEY],
            TriggerOp.SET,
        )

    def sort(
        self,
        *,
        key: Callable[[T], Any] | None = None,
        reverse: bool = False,
    ) -> None:
        if self._is_readonly:
            _warn_readonly("list", "sort")
            return
        raw = self._raw
        raw.sort(key=key, reverse=reverse)
        _trigger_keys(
            raw,
            [*range(len(raw)), _ITERATE_KEY],
            TriggerOp.SET,
        )

    def index(self, value: T, start: int = 0, stop: int = 9223372036854775807) -> int:
        _track(self._raw, _ITERATE_KEY)
        return self._raw.index(to_raw(value), start, stop)

    def count(self, value: T) -> int:
        _track(self._raw, _ITERATE_KEY)
        return self._raw.count(to_raw(value))

    def copy(self) -> list[T]:
        return [self._wrap(item) for item in self._raw]

    def __repr__(self) -> str:
        return f"reactive({self._raw!r})"

    def __eq__(self, other: object) -> bool:
        return self._raw == to_raw(other)


class ReactiveSet(_ProxyBase, MutableSet[T]):
    __slots__ = ("_raw", "_is_shallow", "_is_readonly")

    _raw: set[T]
    _is_shallow: bool
    _is_readonly: bool

    def __init__(
        self, raw: set[T], *, shallow: bool = False, readonly: bool = False
    ) -> None:
        object.__setattr__(self, "_raw", raw)
        object.__setattr__(self, "_is_shallow", shallow)
        object.__setattr__(self, "_is_readonly", readonly)

    def __contains__(self, item: object) -> bool:
        _track(self._raw, item)
        return item in self._raw

    def __iter__(self) -> Iterator[T]:
        _track(self._raw, _ITERATE_KEY)
        return iter(self._raw)

    def __len__(self) -> int:
        _track(self._raw, _ITERATE_KEY)
        return len(self._raw)

    def add(self, value: T) -> None:
        if self._is_readonly:
            _warn_readonly("set", "add to")
            return
        raw_value = to_raw(value)
        if raw_value in self._raw:
            return
        self._raw.add(raw_value)
        _trigger_keys(self._raw, (raw_value, _ITERATE_KEY), TriggerOp.ADD)

    def discard(self, value: T) -> None:
        if self._is_readonly:
            _warn_readonly("set", "discard from")
            return
        raw_value = to_raw(value)
        if raw_value not in self._raw:
            return
        self._raw.discard(raw_value)
        _trigger_keys(self._raw, (raw_value, _ITERATE_KEY), TriggerOp.DELETE)

    def remove(self, value: T) -> None:
        raw_value = to_raw(value)
        if raw_value not in self._raw:
            raise KeyError(value)
        self.discard(value)

    def pop(self) -> T:
        if self._is_readonly:
            _warn_readonly("set", "pop from")
            raise TypeError("Cannot pop from a readonly reactive set")
        if not self._raw:
            raise KeyError("pop from an empty set")
        value = self._raw.pop()
        _trigger_keys(self._raw, (value, _ITERATE_KEY), TriggerOp.DELETE)
        return value

    def clear(self) -> None:
        if self._is_readonly:
            _warn_readonly("set", "clear")
            return
        if not self._raw:
            return
        old_items = list(self._raw)
        self._raw.clear()
        _trigger_keys(self._raw, [*old_items, _ITERATE_KEY], TriggerOp.DELETE)

    def update(self, *others: Iterable[T]) -> None:
        if self._is_readonly:
            _warn_readonly("set", "update")
            return
        old_items = set(self._raw)
        self._raw.update(*others)
        added = self._raw - old_items
        if added:
            _trigger_keys(
                self._raw, [*added, _ITERATE_KEY], TriggerOp.ADD
            )

    def difference_update(self, *others: Iterable[T]) -> None:
        if self._is_readonly:
            _warn_readonly("set", "difference_update")
            return
        old_items = set(self._raw)
        self._raw.difference_update(*others)
        removed = old_items - self._raw
        if removed:
            _trigger_keys(
                self._raw, [*removed, _ITERATE_KEY], TriggerOp.DELETE
            )

    def intersection_update(self, *others: Iterable[T]) -> None:
        if self._is_readonly:
            _warn_readonly("set", "intersection_update")
            return
        old_items = set(self._raw)
        self._raw.intersection_update(*others)
        removed = old_items - self._raw
        if removed:
            _trigger_keys(
                self._raw, [*removed, _ITERATE_KEY], TriggerOp.DELETE
            )

    def symmetric_difference_update(self, other: Iterable[T]) -> None:
        if self._is_readonly:
            _warn_readonly("set", "symmetric_difference_update")
            return
        old_items = set(self._raw)
        self._raw.symmetric_difference_update(other)
        added = self._raw - old_items
        removed = old_items - self._raw
        if added or removed:
            _trigger_keys(
                self._raw,
                [*added, *removed, _ITERATE_KEY],
                TriggerOp.SET,
            )

    def union(self, *others: Iterable[T]) -> set[T]:
        _track(self._raw, _ITERATE_KEY)
        return self._raw.union(*others)

    def intersection(self, *others: Iterable[T]) -> set[T]:
        _track(self._raw, _ITERATE_KEY)
        return self._raw.intersection(*others)

    def difference(self, *others: Iterable[T]) -> set[T]:
        _track(self._raw, _ITERATE_KEY)
        return self._raw.difference(*others)

    def symmetric_difference(self, other: Iterable[T]) -> set[T]:
        _track(self._raw, _ITERATE_KEY)
        return self._raw.symmetric_difference(other)

    def issubset(self, other: Iterable[T]) -> bool:
        _track(self._raw, _ITERATE_KEY)
        return self._raw.issubset(other)

    def issuperset(self, other: Iterable[T]) -> bool:
        _track(self._raw, _ITERATE_KEY)
        return self._raw.issuperset(other)

    def isdisjoint(self, other: Iterable[T]) -> bool:
        _track(self._raw, _ITERATE_KEY)
        return self._raw.isdisjoint(other)

    def copy(self) -> set[T]:
        return set(self._raw)

    def __or__(self, other: AbstractSet[U]) -> set[T | U]:
        _track(self._raw, _ITERATE_KEY)
        return self._raw.union(other)

    def __and__(self, other: AbstractSet[Any]) -> set[T]:
        _track(self._raw, _ITERATE_KEY)
        return self._raw.intersection(other)

    def __sub__(self, other: AbstractSet[Any]) -> set[T]:
        _track(self._raw, _ITERATE_KEY)
        return self._raw.difference(other)

    def __xor__(self, other: AbstractSet[U]) -> set[T | U]:
        _track(self._raw, _ITERATE_KEY)
        return self._raw.symmetric_difference(other)

    def __ior__(  # type: ignore[misc]
        self, other: AbstractSet[Any]
    ) -> ReactiveSet[T]:
        self.update(cast(Iterable[T], other))
        return self

    def __iand__(self, other: AbstractSet[Any]) -> ReactiveSet[T]:
        self.intersection_update(other)
        return self

    def __isub__(self, other: AbstractSet[Any]) -> ReactiveSet[T]:
        self.difference_update(other)
        return self

    def __ixor__(  # type: ignore[misc]
        self, other: AbstractSet[Any]
    ) -> ReactiveSet[T]:
        self.symmetric_difference_update(cast(Iterable[T], other))
        return self

    def __repr__(self) -> str:
        return f"reactive({self._raw!r})"

    def __eq__(self, other: object) -> bool:
        return self._raw == to_raw(other)


class ReactiveObject(_ProxyBase, Generic[T]):
    __slots__ = ("_raw", "_is_shallow", "_is_readonly")

    _raw: T
    _is_shallow: bool
    _is_readonly: bool

    def __init__(
        self, raw: T, *, shallow: bool = False, readonly: bool = False
    ) -> None:
        object.__setattr__(self, "_raw", raw)
        object.__setattr__(self, "_is_shallow", shallow)
        object.__setattr__(self, "_is_readonly", readonly)

    def _wrap(self, value: Any) -> Any:
        return _wrap(
            value, shallow=self._is_shallow, readonly=self._is_readonly
        )

    def __getattr__(self, name: str) -> Any:
        raw = object.__getattribute__(self, "_raw")
        descriptor = _get_descriptor(type(raw), name)
        if isinstance(descriptor, property):
            if descriptor.fget is None:
                raise AttributeError(name)
            return self._wrap(descriptor.fget(self))
        raw_dict = getattr(raw, "__dict__", None)
        if isinstance(raw_dict, dict) and name in raw_dict:
            value = raw_dict[name]
            _track(raw, name)
            return self._wrap(value)
        if isinstance(descriptor, types.FunctionType):
            return types.MethodType(descriptor, self)
        try:
            value = getattr(raw, name)
        except AttributeError:
            _track(raw, name)
            raise
        _track(raw, name)
        if isinstance(value, types.MethodType) and value.__self__ is raw:
            return types.MethodType(value.__func__, self)
        return self._wrap(value)

    def __setattr__(self, name: str, value: Any) -> None:
        if name in ("_raw", "_is_shallow", "_is_readonly"):
            object.__setattr__(self, name, value)
            return
        raw = object.__getattribute__(self, "_raw")
        if object.__getattribute__(self, "_is_readonly"):
            _warn_readonly("object", f"set attribute {name!r} on")
            return
        descriptor = _get_descriptor(type(raw), name)
        if isinstance(descriptor, property):
            if descriptor.fset is None:
                raise AttributeError(f"property {name!r} has no setter")
            descriptor.fset(self, value)
            return
        raw_dict = getattr(raw, "__dict__", None)
        if isinstance(raw_dict, dict):
            had_attr = name in raw_dict
        else:
            had_attr = hasattr(raw, name)
        new_value = to_raw(value)
        if had_attr:
            old_value = getattr(raw, name)
            if not has_changed(old_value, new_value):
                return
            setattr(raw, name, new_value)
            _trigger(raw, name, TriggerOp.SET)
        else:
            setattr(raw, name, new_value)
            _trigger(raw, name, TriggerOp.ADD)

    def __delattr__(self, name: str) -> None:
        raw = object.__getattribute__(self, "_raw")
        if object.__getattribute__(self, "_is_readonly"):
            _warn_readonly("object", f"delete attribute {name!r} from")
            return
        if not hasattr(raw, name):
            raise AttributeError(name)
        delattr(raw, name)
        _trigger(raw, name, TriggerOp.DELETE)

    def __repr__(self) -> str:
        return f"reactive({self._raw!r})"

    def __dir__(self) -> Iterable[str]:
        return dir(self._raw)

    def __eq__(self, other: object) -> bool:
        return bool(self._raw == to_raw(other))

    def __hash__(self) -> int:
        return hash(self._raw)


@overload
def reactive(obj: dict[K, V]) -> ReactiveDict[K, V]: ...


@overload
def reactive(obj: list[T]) -> ReactiveList[T]: ...


@overload
def reactive(obj: set[T]) -> ReactiveSet[T]: ...


@overload
def reactive(obj: T) -> T: ...


def reactive(obj: Any) -> Any:
    if isinstance(obj, _ProxyBase):
        return obj
    return _create_proxy(obj, shallow=False, readonly=False)


@overload
def shallow_reactive(obj: dict[K, V]) -> ReactiveDict[K, V]: ...


@overload
def shallow_reactive(obj: list[T]) -> ReactiveList[T]: ...


@overload
def shallow_reactive(obj: set[T]) -> ReactiveSet[T]: ...


@overload
def shallow_reactive(obj: T) -> T: ...


def shallow_reactive(obj: Any) -> Any:
    if isinstance(obj, _ProxyBase):
        return obj
    return _create_proxy(obj, shallow=True, readonly=False)


@overload
def readonly(obj: dict[K, V]) -> Mapping[K, V]: ...


@overload
def readonly(obj: list[T]) -> Sequence[T]: ...


@overload
def readonly(obj: set[T]) -> AbstractSet[T]: ...


@overload
def readonly(obj: T) -> T: ...


def readonly(obj: Any) -> Any:
    raw = to_raw(obj) if isinstance(obj, _ProxyBase) else obj
    return _create_proxy(raw, shallow=False, readonly=True)


@overload
def shallow_readonly(obj: dict[K, V]) -> Mapping[K, V]: ...


@overload
def shallow_readonly(obj: list[T]) -> Sequence[T]: ...


@overload
def shallow_readonly(obj: set[T]) -> AbstractSet[T]: ...


@overload
def shallow_readonly(obj: T) -> T: ...


def shallow_readonly(obj: Any) -> Any:
    raw = to_raw(obj) if isinstance(obj, _ProxyBase) else obj
    return _create_proxy(raw, shallow=True, readonly=True)
