from __future__ import annotations

import inspect
from collections.abc import Callable, Iterator, Mapping
from typing import Any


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
