from __future__ import annotations

import inspect
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Any, Literal, TypeVar, overload

T = TypeVar("T")
K = TypeVar("K")
V = TypeVar("V")


def invoke_event(fn: Callable[..., Any], args: tuple[Any, ...]) -> Any:
    try:
        signature = inspect.signature(fn)
    except (TypeError, ValueError):
        try:
            return fn(*args)
        except TypeError:
            return fn()

    parameters = list(signature.parameters.values())
    positional = [
        parameter
        for parameter in parameters
        if parameter.kind
        in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
    ]
    has_varargs = any(
        parameter.kind == inspect.Parameter.VAR_POSITIONAL
        for parameter in parameters
    )
    if has_varargs:
        return fn(*args)
    if not positional:
        return fn()
    return fn(*args[: len(positional)])


@overload
def iterate_v_for(
    source: Mapping[K, V], arity: Literal[1]
) -> Iterator[V]: ...


@overload
def iterate_v_for(
    source: Iterable[T], arity: Literal[1]
) -> Iterator[T]: ...


@overload
def iterate_v_for(
    source: Mapping[K, V], arity: Literal[2]
) -> Iterator[tuple[V, K]]: ...


@overload
def iterate_v_for(
    source: Sequence[T], arity: Literal[2]
) -> Iterator[tuple[T, int]]: ...


@overload
def iterate_v_for(
    source: Iterable[Any], arity: Literal[2]
) -> Iterator[tuple[Any, Any]]: ...


@overload
def iterate_v_for(
    source: Mapping[K, V], arity: Literal[3]
) -> Iterator[tuple[V, K, int]]: ...


@overload
def iterate_v_for(
    source: Sequence[T], arity: Literal[3]
) -> Iterator[tuple[T, int, None]]: ...


@overload
def iterate_v_for(
    source: Iterable[Any], arity: Literal[3]
) -> Iterator[tuple[Any, Any, Any]]: ...


def iterate_v_for(source: Any, arity: int) -> Iterator[Any]:
    if isinstance(source, Mapping):
        if arity == 1:
            yield from source.values()
            return
        for index, (key, value) in enumerate(source.items()):
            if arity == 2:
                yield (value, key)
            else:
                yield (value, key, index)
        return
    if arity == 1:
        yield from source
        return
    for index, value in enumerate(source):
        if arity == 2:
            yield (value, index)
        else:
            yield (value, index, None)


def check_expression(_value: Any) -> None:
    """No-op helper referenced by generated type-check sources."""
    return None
