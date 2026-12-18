from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any, Generic, TypeVar, cast

from ..reactivity.core import EffectHandle, effect
from .vnode import VNode, _FragmentType, _TextType

El = TypeVar("El")
Container = TypeVar("Container")


class RendererOption(ABC, Generic[El, Container]):
    @abstractmethod
    def create_element(self, tag: str) -> El: ...

    @abstractmethod
    def create_text(self, text: str) -> El: ...

    @abstractmethod
    def set_text(self, el: El, text: str) -> None: ...

    @abstractmethod
    def patch_prop(
        self, el: El, key: str, old_value: Any, new_value: Any
    ) -> None: ...

    @abstractmethod
    def insert(
        self, el: El, parent: El | Container, anchor: El | None = None
    ) -> None: ...

    @abstractmethod
    def move(
        self, el: El, parent: El | Container, anchor: El | None = None
    ) -> None: ...

    @abstractmethod
    def remove(self, el: El, parent: El | Container) -> None: ...


class Renderer(Generic[El, Container]):
    def __init__(self, option: RendererOption[El, Container]) -> None:
        self.option = option
        self._roots: dict[int, VNode] = {}

    def render(self, vnode: VNode | None, container: Container) -> None:
        key = id(container)
        old_root = self._roots.get(key)
        if vnode is None:
            if old_root is not None:
                self._unmount(old_root, container)
                del self._roots[key]
            return
        self._patch(old_root, vnode, container)
        self._roots[key] = vnode

    def mount(
        self,
        source: VNode | Callable[[], VNode | None],
        container: Container,
    ) -> EffectHandle[None]:
        def render_fn() -> None:
            vnode = source() if callable(source) else source
            self.render(vnode, container)

        return effect(render_fn)

    def unmount(self, container: Container) -> None:
        key = id(container)
        old_root = self._roots.pop(key, None)
        if old_root is not None:
            self._unmount(old_root, container)

    def _element_of(self, vnode: VNode) -> El:
        if vnode.el is None:
            raise RuntimeError("VNode is not mounted")
        return cast(El, vnode.el)

    def _node_element(self, vnode: VNode) -> El | None:
        if vnode.el is None:
            return None
        return cast(El, vnode.el)

    def _patch(
        self,
        n1: VNode | None,
        n2: VNode,
        container: El | Container,
        anchor: El | None = None,
    ) -> None:
        if n1 is n2:
            return
        if n1 is not None and (n1.type != n2.type or n1.key != n2.key):
            self._unmount(n1, container)
            n1 = None

        node_type = n2.type
        if isinstance(node_type, _TextType):
            self._patch_text(n1, n2, container, anchor)
        elif isinstance(node_type, _FragmentType):
            if n1 is None:
                for child in n2.children:
                    self._patch(None, child, container, anchor)
            else:
                self._patch_children(n1.children, n2.children, container)
        else:
            if n1 is None:
                self._mount_element(n2, container, anchor)
            else:
                self._patch_element(n1, n2, container)

    def _patch_text(
        self,
        n1: VNode | None,
        n2: VNode,
        container: El | Container,
        anchor: El | None,
    ) -> None:
        if n1 is None:
            el = self.option.create_text(n2.text)
            n2.el = el
            self.option.insert(el, container, anchor)
            return
        el = self._element_of(n1)
        n2.el = el
        if n1.text != n2.text:
            self.option.set_text(el, n2.text)

    def _mount_element(
        self, vnode: VNode, container: El | Container, anchor: El | None
    ) -> None:
        el = self.option.create_element(cast(str, vnode.type))
        vnode.el = el
        for key, value in vnode.props.items():
            self.option.patch_prop(el, key, None, value)
        for child in vnode.children:
            self._patch(None, child, el, None)
        self.option.insert(el, container, anchor)

    def _patch_element(self, n1: VNode, n2: VNode, container: El | Container) -> None:
        el = self._element_of(n1)
        n2.el = el
        old_props = n1.props
        new_props = n2.props
        for key, new_value in new_props.items():
            if key in old_props and old_props[key] is new_value:
                continue
            self.option.patch_prop(el, key, old_props.get(key), new_value)
        for key, old_value in old_props.items():
            if key not in new_props:
                self.option.patch_prop(el, key, old_value, None)
        self._patch_children(n1.children, n2.children, el)

    def _patch_children(
        self,
        old_children: list[VNode],
        new_children: list[VNode],
        container: El | Container,
    ) -> None:
        if not old_children and not new_children:
            return
        if not old_children:
            for child in new_children:
                self._patch(None, child, container)
            return
        if not new_children:
            for child in reversed(old_children):
                self._unmount(child, container)
            return

        if all(child.key is not None for child in old_children) and all(
            child.key is not None for child in new_children
        ):
            self._patch_keyed_children(old_children, new_children, container)
            return

        common = min(len(old_children), len(new_children))
        for index in range(common):
            self._patch(old_children[index], new_children[index], container)
        if len(new_children) > len(old_children):
            for index in range(len(old_children), len(new_children)):
                self._patch(None, new_children[index], container)
        else:
            for index in range(len(old_children) - 1, len(new_children) - 1, -1):
                self._unmount(old_children[index], container)

    def _patch_keyed_children(
        self,
        old_children: list[VNode],
        new_children: list[VNode],
        container: El | Container,
    ) -> None:
        old_by_key = {child.key: child for child in old_children}
        matched: set[int] = set()
        anchor: El | None = None

        for child in reversed(new_children):
            old = old_by_key.get(child.key)
            if old is not None:
                self._patch(old, child, container)
                matched.add(id(old))
                el = self._node_element(child)
                if el is not None:
                    self.option.move(el, container, anchor)
                    anchor = el
            else:
                self._patch(None, child, container, anchor)
                el = self._node_element(child)
                if el is not None:
                    anchor = el

        for old in old_children:
            if id(old) not in matched:
                self._unmount(old, container)

    def _unmount(self, vnode: VNode, container: El | Container) -> None:
        node_type = vnode.type
        if isinstance(node_type, _FragmentType):
            for child in vnode.children:
                self._unmount(child, container)
            return
        if vnode.el is None:
            return
        el = cast(El, vnode.el)
        if not isinstance(node_type, _TextType):
            for key, value in vnode.props.items():
                self.option.patch_prop(el, key, value, None)
        self.option.remove(el, container)
        vnode.el = None
