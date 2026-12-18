from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any


class _TextType:
    __slots__ = ()

    def __repr__(self) -> str:
        return "Text"


class _FragmentType:
    __slots__ = ()

    def __repr__(self) -> str:
        return "Fragment"


Text = _TextType()
Fragment = _FragmentType()

VNodeType = str | _TextType | _FragmentType


@dataclass
class VNode:
    type: VNodeType
    props: dict[str, Any] = field(default_factory=dict)
    children: list[VNode] = field(default_factory=list)
    key: Any = None
    text: str = ""
    el: object | None = field(default=None, init=False, repr=False, compare=False)


type VChild = VNode | str | int | float | None | Iterable[VChild]


def _normalize_child(child: VChild, result: list[VNode]) -> None:
    if child is None or isinstance(child, bool):
        return
    if isinstance(child, VNode):
        if isinstance(child.type, _FragmentType):
            result.extend(child.children)
        else:
            result.append(child)
        return
    if isinstance(child, str):
        result.append(VNode(type=Text, text=child))
        return
    if isinstance(child, (int, float)):
        result.append(VNode(type=Text, text=str(child)))
        return
    for item in child:
        _normalize_child(item, result)


def normalize_children(children: Iterable[VChild]) -> list[VNode]:
    result: list[VNode] = []
    for child in children:
        _normalize_child(child, result)
    return result


def VElement(tag: str, *children: VChild, key: Any = None, **props: Any) -> VNode:
    return VNode(
        type=tag,
        props=dict(props),
        children=normalize_children(children),
        key=key,
    )


def VFragment(*children: VChild, key: Any = None) -> VNode:
    return VNode(
        type=Fragment,
        children=normalize_children(children),
        key=key,
    )


def VText(text: str) -> VNode:
    return VNode(type=Text, text=text)


