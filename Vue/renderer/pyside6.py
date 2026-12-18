from __future__ import annotations

import warnings
from collections.abc import Callable
from typing import Any, cast

import shiboken6
from PySide6 import QtWidgets
from PySide6.QtCore import QObject
from PySide6.QtWidgets import (
    QBoxLayout,
    QLabel,
    QLayout,
    QSizePolicy,
    QWidget,
)

from .renderer import Renderer, RendererOption
from .vnode import VChild, VElement, VNode, normalize_children

QtElement = QWidget | QLayout
QtParent = QWidget | QLayout


def _snake_to_camel(name: str) -> str:
    parts = name.split("_")
    if not parts:
        return name
    return parts[0] + "".join(part.capitalize() for part in parts[1:])


def _snake_to_pascal(name: str) -> str:
    return "".join(part.capitalize() for part in name.split("_"))


class PySide6RendererOption(RendererOption[QtElement, QWidget]):
    def __init__(self) -> None:
        self._listeners: dict[int, dict[str, Callable[..., Any]]] = {}

    def create_element(self, tag: str) -> QtElement:
        cls = getattr(QtWidgets, tag, None)
        if cls is None or not isinstance(cls, type):
            raise ValueError(f"Unknown Qt widget class: {tag!r}")
        try:
            instance = cls()
        except Exception as exc:
            raise ValueError(
                f"Cannot instantiate Qt widget class {tag!r}: {exc}"
            ) from exc
        if not isinstance(instance, (QWidget, QLayout)):
            raise TypeError(f"{tag!r} is not a QWidget or QLayout")
        return instance

    def create_text(self, text: str) -> QtElement:
        return QLabel(text)

    def set_text(self, el: QtElement, text: str) -> None:
        setter = getattr(el, "setText", None)
        if callable(setter):
            setter(text)
            return
        warnings.warn(
            f"{type(el).__name__} does not support text children", stacklevel=2
        )

    def patch_prop(
        self, el: QtElement, key: str, old_value: Any, new_value: Any
    ) -> None:
        if key.startswith("on_"):
            self._patch_event(el, key[3:], new_value)
            return

        if key == "text":
            if old_value is not None and new_value is not None:
                try:
                    if old_value == new_value:
                        return
                except Exception:
                    pass
            if new_value is None:
                new_value = ""
            setter = getattr(el, "setText", None)
            if callable(setter):
                setter(str(new_value))
            else:
                warnings.warn(
                    f"{type(el).__name__} has no setText method", stacklevel=2
                )
            return

        if key == "expand":
            if new_value and isinstance(el, QWidget):
                el.setSizePolicy(
                    QSizePolicy.Policy.Expanding,
                    QSizePolicy.Policy.Expanding,
                )
            return

        if key == "contents_margins":
            if new_value is None:
                return
            values = tuple(int(value) for value in new_value)
            if len(values) != 4:
                warnings.warn(
                    "contents_margins must be a 4-tuple of ints", stacklevel=2
                )
                return
            el.setContentsMargins(*values)
            return

        if new_value is None:
            return
        if old_value is not None:
            try:
                if old_value == new_value:
                    return
            except Exception:
                pass

        setter_name = "set" + _snake_to_pascal(key)
        setter = getattr(el, setter_name, None)
        if callable(setter):
            setter(new_value)
            return
        if hasattr(el, key):
            try:
                setattr(el, key, new_value)
                return
            except Exception:
                pass
        warnings.warn(
            f"Unsupported prop {key!r} for {type(el).__name__}", stacklevel=2
        )

    def _patch_event(
        self, el: QtElement, signal_name: str, new_value: Any
    ) -> None:
        signal_obj = getattr(el, signal_name, None)
        canonical = signal_name
        if signal_obj is None:
            camel = _snake_to_camel(signal_name)
            signal_obj = getattr(el, camel, None)
            canonical = camel
        if signal_obj is None or not hasattr(signal_obj, "connect"):
            warnings.warn(
                f"Signal {signal_name!r} not found on {type(el).__name__}",
                stacklevel=3,
            )
            return

        handlers = self._listeners.setdefault(id(el), {})
        previous = handlers.get(canonical)
        if previous is not None and previous is new_value:
            return
        if previous is not None:
            try:
                signal_obj.disconnect(previous)
            except (RuntimeError, TypeError):
                pass
            del handlers[canonical]
        if new_value is not None:
            if not callable(new_value):
                warnings.warn(
                    f"Event handler for {signal_name!r} must be callable",
                    stacklevel=3,
                )
                return
            signal_obj.connect(new_value)
            handlers[canonical] = new_value

    def _get_layout(self, parent: QtParent) -> QLayout | None:
        if isinstance(parent, QLayout):
            return parent
        if isinstance(parent, QWidget):
            return parent.layout()
        raise TypeError(f"Unsupported parent: {type(parent).__name__}")

    def _insert_widget(
        self, layout: QLayout, widget: QWidget, anchor: QtElement | None
    ) -> None:
        if isinstance(anchor, QWidget):
            index = layout.indexOf(anchor)
            if index >= 0:
                insert_widget = getattr(layout, "insertWidget", None)
                if callable(insert_widget):
                    insert_widget(index, widget)
                    return
        if isinstance(layout, QBoxLayout):
            layout.addWidget(widget)
            return
        add_widget = getattr(layout, "addWidget", None)
        if callable(add_widget):
            try:
                add_widget(widget)
                return
            except TypeError as exc:
                raise TypeError(
                    f"Layout {type(layout).__name__} requires explicit placement"
                ) from exc
        raise TypeError(f"Cannot insert a widget into {type(layout).__name__}")

    def insert(
        self,
        el: QtElement,
        parent: QtParent,
        anchor: QtElement | None = None,
    ) -> None:
        if isinstance(el, QLayout):
            if isinstance(parent, QWidget):
                parent.setLayout(el)
                return
            if isinstance(parent, QBoxLayout):
                if isinstance(anchor, QLayout):
                    index = parent.indexOf(anchor)
                    if index >= 0:
                        parent.insertLayout(index, el)
                        return
                parent.addLayout(el)
                return
            raise TypeError(
                f"Cannot insert a layout into {type(parent).__name__}"
            )
        if isinstance(el, QWidget):
            layout = self._get_layout(parent)
            if layout is not None:
                self._insert_widget(layout, el, anchor)
                return
            if isinstance(parent, QWidget):
                el.setParent(parent)
                return
            raise TypeError(
                f"Cannot insert a widget into {type(parent).__name__}"
            )

    def move(
        self,
        el: QtElement,
        parent: QtParent,
        anchor: QtElement | None = None,
    ) -> None:
        if isinstance(el, QWidget):
            layout = self._get_layout(parent)
            if layout is not None:
                if layout.indexOf(el) >= 0:
                    layout.removeWidget(el)
                self._insert_widget(layout, el, anchor)
                return
            if isinstance(parent, QWidget):
                el.setParent(parent)
                return
            raise TypeError(f"Cannot move a widget inside {type(parent).__name__}")

    def _clear_listeners(self, el: QtElement) -> None:
        ids = {id(el)}
        if isinstance(el, QObject):
            try:
                for child in el.findChildren(QObject):
                    ids.add(id(child))
            except Exception:
                pass
        for obj_id in ids:
            self._listeners.pop(obj_id, None)

    def remove(self, el: QtElement, parent: QtParent) -> None:
        self._clear_listeners(el)
        if isinstance(el, QWidget):
            layout = self._get_layout(parent)
            if layout is not None and layout.indexOf(el) >= 0:
                layout.removeWidget(el)
            el.setParent(None)
            el.deleteLater()
            return
        if isinstance(el, QLayout):
            if isinstance(parent, QWidget):
                if parent.layout() is el:
                    shiboken6.delete(el)
                else:
                    el.deleteLater()
                return
            if isinstance(parent, QLayout):
                parent.removeItem(el)
                shiboken6.delete(el)
                return
            raise TypeError(f"Unsupported parent: {type(parent).__name__}")


class PySide6Renderer(Renderer[QtElement, QWidget]):
    def __init__(self) -> None:
        super().__init__(PySide6RendererOption())


def VWidget(*children: VChild, key: Any = None) -> VNode:
    return VElement("QWidget", *children, key=key)


def VLabel(text: str = "", *, key: Any = None) -> VNode:
    props: dict[str, Any] = {}
    if text != "":
        props["text"] = text
    return VNode(type="QLabel", props=props, key=key)


def VButton(
    text: str = "",
    *,
    clicked: Callable[[], None] | None = None,
    key: Any = None,
) -> VNode:
    props: dict[str, Any] = {"text": text}
    if clicked is not None:
        props["on_clicked"] = clicked
    return VNode(type="QPushButton", props=props, key=key)


def VHBoxLayout(
    *children: VChild,
    spacing: int | None = None,
    contents_margins: tuple[int, int, int, int] | None = None,
    key: Any = None,
) -> VNode:
    props: dict[str, Any] = {}
    if spacing is not None:
        props["spacing"] = spacing
    if contents_margins is not None:
        props["contents_margins"] = contents_margins
    return VNode(
        type="QHBoxLayout",
        props=props,
        children=normalize_children(children),
        key=key,
    )


def VVBoxLayout(
    *children: VChild,
    spacing: int | None = None,
    contents_margins: tuple[int, int, int, int] | None = None,
    key: Any = None,
) -> VNode:
    props: dict[str, Any] = {}
    if spacing is not None:
        props["spacing"] = spacing
    if contents_margins is not None:
        props["contents_margins"] = contents_margins
    return VNode(
        type="QVBoxLayout",
        props=props,
        children=normalize_children(children),
        key=key,
    )


def VLineEdit(
    text: str = "",
    *,
    placeholder: str = "",
    on_text_changed: Callable[[str], None] | None = None,
    key: Any = None,
) -> VNode:
    props: dict[str, Any] = {"text": text}
    if placeholder:
        props["placeholder_text"] = placeholder
    if on_text_changed is not None:
        props["on_text_changed"] = on_text_changed
    return VNode(type="QLineEdit", props=props, key=key)
