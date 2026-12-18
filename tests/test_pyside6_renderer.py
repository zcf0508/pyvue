from __future__ import annotations

from typing import Any, cast

from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from Vue import reactive
from Vue.renderer import (
    PySide6Renderer,
    VButton,
    VElement,
    VFragment,
    VHBoxLayout,
    VLabel,
    VLineEdit,
    VVBoxLayout,
    VWidget,
)


def _layout_widgets(layout: QLayout) -> list[QWidget]:
    widgets: list[QWidget] = []
    for index in range(layout.count()):
        widget = layout.itemAt(index).widget()
        if widget is not None:
            widgets.append(widget)
    return widgets


def _texts(layout: QLayout) -> list[str]:
    result: list[str] = []
    for widget in _layout_widgets(layout):
        text_method = getattr(widget, "text", None)
        if callable(text_method):
            result.append(str(text_method()))
        else:
            result.append(type(widget).__name__)
    return result


def test_mount_update_and_click_event(qapp: Any) -> None:
    state = reactive({"count": 0})
    window = QWidget()
    renderer = PySide6Renderer()

    def view() -> Any:
        return VHBoxLayout(
            VLabel(text=f"count={state['count']}"),
            VButton(
                text="add",
                clicked=lambda: state.__setitem__(
                    "count", state["count"] + 1
                ),
            ),
        )

    handle = renderer.mount(view, window)
    layout = window.layout()
    assert isinstance(layout, QHBoxLayout)
    assert layout.count() == 2

    label = layout.itemAt(0).widget()
    button = layout.itemAt(1).widget()
    assert isinstance(label, QLabel)
    assert isinstance(button, QPushButton)
    assert label.text() == "count=0"
    assert button.text() == "add"

    button.click()
    assert state["count"] == 1
    assert label.text() == "count=1"
    assert layout.itemAt(0).widget() is label

    button.click()
    assert state["count"] == 2
    assert label.text() == "count=2"

    handle.stop()
    renderer.unmount(window)
    assert window.layout() is None


def test_keyed_children_preserve_widget_identity(qapp: Any) -> None:
    state = reactive(
        {
            "items": [
                {"id": 1, "text": "a"},
                {"id": 2, "text": "b"},
                {"id": 3, "text": "c"},
            ]
        }
    )
    window = QWidget()
    renderer = PySide6Renderer()

    def view() -> Any:
        return VHBoxLayout(
            *[
                VLabel(text=item["text"], key=item["id"])
                for item in state["items"]
            ]
        )

    handle = renderer.mount(view, window)
    layout = window.layout()
    assert isinstance(layout, QHBoxLayout)
    assert _texts(layout) == ["a", "b", "c"]
    initial_widgets = {widget.text(): widget for widget in _layout_widgets(layout)}

    state["items"].reverse()
    assert _texts(layout) == ["c", "b", "a"]
    widgets = _layout_widgets(layout)
    assert widgets[0] is initial_widgets["c"]
    assert widgets[1] is initial_widgets["b"]
    assert widgets[2] is initial_widgets["a"]

    state["items"].pop(0)
    assert _texts(layout) == ["b", "a"]
    assert _layout_widgets(layout)[0] is initial_widgets["b"]

    state["items"].append({"id": 4, "text": "d"})
    assert _texts(layout) == ["b", "a", "d"]

    handle.stop()
    renderer.unmount(window)


def test_unkeyed_children_grow_shrink_and_update(qapp: Any) -> None:
    state = reactive({"title": "hello", "items": ["a", "b"]})
    window = QWidget()
    renderer = PySide6Renderer()

    def view() -> Any:
        return VVBoxLayout(
            VLabel(text=state["title"]),
            *[VLabel(text=item) for item in state["items"]],
        )

    handle = renderer.mount(view, window)
    layout = window.layout()
    assert isinstance(layout, QVBoxLayout)
    assert _texts(layout) == ["hello", "a", "b"]
    title_label = layout.itemAt(0).widget()

    state["title"] = "world"
    assert title_label.text() == "world"
    assert _texts(layout) == ["world", "a", "b"]

    state["items"].append("c")
    assert _texts(layout) == ["world", "a", "b", "c"]

    state["items"][0] = "z"
    assert _texts(layout) == ["world", "z", "b", "c"]

    state["items"].pop()
    assert _texts(layout) == ["world", "z", "b"]

    handle.stop()
    renderer.unmount(window)


def test_conditional_element_type_switch_and_none(qapp: Any) -> None:
    state = reactive({"mode": "label"})
    window = QWidget()
    renderer = PySide6Renderer()

    def view() -> Any:
        if state["mode"] == "label":
            child = VLabel(text="node")
        elif state["mode"] == "button":
            child = VButton(text="node")
        else:
            child = None
        return VHBoxLayout(child)

    handle = renderer.mount(view, window)
    layout = window.layout()
    assert isinstance(layout, QHBoxLayout)
    assert isinstance(layout.itemAt(0).widget(), QLabel)

    state["mode"] = "button"
    assert layout.count() == 1
    assert isinstance(layout.itemAt(0).widget(), QPushButton)

    state["mode"] = "none"
    assert layout.count() == 0

    state["mode"] = "label"
    assert layout.count() == 1
    assert isinstance(layout.itemAt(0).widget(), QLabel)

    handle.stop()
    renderer.unmount(window)


def test_nested_widget_with_layout(qapp: Any) -> None:
    state = reactive({"text": "hello"})
    window = QWidget()
    renderer = PySide6Renderer()

    def view() -> Any:
        return VHBoxLayout(
            VWidget(VVBoxLayout(VLabel(text=state["text"]))),
            VLabel(text="side"),
        )

    handle = renderer.mount(view, window)
    layout = window.layout()
    assert isinstance(layout, QHBoxLayout)
    widget = layout.itemAt(0).widget()
    assert isinstance(widget, QWidget)
    inner_layout = widget.layout()
    assert isinstance(inner_layout, QVBoxLayout)
    inner_label = inner_layout.itemAt(0).widget()
    assert isinstance(inner_label, QLabel)
    assert inner_label.text() == "hello"
    assert _texts(layout) == ["QWidget", "side"]

    state["text"] = "updated"
    assert inner_label.text() == "updated"

    handle.stop()
    renderer.unmount(window)


def test_generic_props_and_signals(qapp: Any) -> None:
    events: list[bool] = []
    window = QWidget()
    renderer = PySide6Renderer()

    def view() -> Any:
        return VVBoxLayout(
            VElement(
                "QCheckBox",
                text="check",
                checked=True,
                on_toggled=lambda checked: events.append(bool(checked)),
            )
        )

    handle = renderer.mount(view, window)
    layout = window.layout()
    assert isinstance(layout, QVBoxLayout)
    checkbox = layout.itemAt(0).widget()
    assert isinstance(checkbox, QCheckBox)
    assert checkbox.text() == "check"
    assert checkbox.isChecked()

    checkbox.setChecked(False)
    assert events == [False]

    handle.stop()
    renderer.unmount(window)


def test_line_edit_props_and_signal(qapp: Any) -> None:
    events: list[str] = []
    state = reactive({"value": "a"})
    window = QWidget()
    renderer = PySide6Renderer()

    def view() -> Any:
        return VVBoxLayout(
            VLineEdit(
                text=state["value"],
                placeholder="type here",
                on_text_changed=lambda text: events.append(text),
            )
        )

    handle = renderer.mount(view, window)
    layout = window.layout()
    assert isinstance(layout, QVBoxLayout)
    line_edit = layout.itemAt(0).widget()
    assert isinstance(line_edit, QLineEdit)
    assert line_edit.text() == "a"
    assert line_edit.placeholderText() == "type here"

    line_edit.setText("b")
    assert events == ["b"]

    state["value"] = "c"
    assert line_edit.text() == "c"

    handle.stop()
    renderer.unmount(window)


def test_fragment_flattening_and_unmount(qapp: Any) -> None:
    window = QWidget()
    renderer = PySide6Renderer()

    handle = renderer.mount(
        lambda: VHBoxLayout(
            VFragment(VLabel(text="a"), VLabel(text="b"))
        ),
        window,
    )
    root_layout = window.layout()
    assert isinstance(root_layout, QHBoxLayout)
    assert _texts(root_layout) == ["a", "b"]

    handle.stop()
    renderer.unmount(window)
    assert window.layout() is None


def test_root_fragment_renders_into_existing_layout(qapp: Any) -> None:
    window = QWidget()
    layout = QHBoxLayout(window)
    renderer = PySide6Renderer()

    renderer.render(
        VFragment(VLabel(text="a"), VLabel(text="b")),
        window,
    )
    assert _texts(layout) == ["a", "b"]

    renderer.unmount(window)
    assert layout.count() == 0


def test_layout_spacing_and_contents_margins(qapp: Any) -> None:
    window = QWidget()
    renderer = PySide6Renderer()

    handle = renderer.mount(
        lambda: VVBoxLayout(
            VLabel(text="a"),
            spacing=12,
            contents_margins=(4, 5, 6, 7),
        ),
        window,
    )
    layout = window.layout()
    assert isinstance(layout, QVBoxLayout)
    assert layout.spacing() == 12
    margins = layout.contentsMargins()
    assert (
        margins.left(),
        margins.top(),
        margins.right(),
        margins.bottom(),
    ) == (4, 5, 6, 7)

    handle.stop()
    renderer.unmount(window)


def test_expanding_spacer(qapp: Any) -> None:
    window = QWidget()
    renderer = PySide6Renderer()

    handle = renderer.mount(
        lambda: VHBoxLayout(VElement("QWidget", expand=True)),
        window,
    )
    layout = window.layout()
    assert isinstance(layout, QHBoxLayout)
    spacer = layout.itemAt(0).widget()
    assert spacer is not None
    policy = spacer.sizePolicy()
    assert policy.horizontalPolicy() == QSizePolicy.Policy.Expanding
    assert policy.verticalPolicy() == QSizePolicy.Policy.Expanding

    handle.stop()
    renderer.unmount(window)
