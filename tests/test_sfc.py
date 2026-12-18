from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QCheckBox, QLabel, QPushButton, QWidget

from Vue import computed, reactive
from Vue.renderer import PySide6Renderer
from Vue.sfc import (
    TemplateSyntaxError,
    compile_sfc,
    compile_template,
    mount_sfc,
    parse_sfc,
)
from Vue.sfc.runtime import invoke_event


def render_template(template: str, namespace: dict[str, Any]) -> Any:
    compiled = compile_template(template)
    render = compiled.bind(namespace)
    return render()


def test_parse_sfc_extracts_blocks() -> None:
    source = """
<script setup>
count = 1
</script>
<template>
  <label>{{ count }}</label>
</template>
<style>
QLabel { color: red; }
</style>
"""
    sfc = parse_sfc(source)
    assert sfc.script.strip() == "count = 1"
    assert "<label>" in sfc.template
    assert "color: red" in sfc.style


def test_parse_sfc_requires_template_and_rejects_duplicates() -> None:
    with pytest.raises(ValueError, match="template"):
        parse_sfc("<script>x = 1</script>")
    with pytest.raises(ValueError, match="Duplicate"):
        parse_sfc(
            "<template><label>a</label></template>"
            "<template><label>b</label></template>"
        )


def test_compile_basic_template() -> None:
    state = reactive({"count": 2})
    node = render_template(
        """
        <hbox spacing="12" contents-margins="1,2,3,4">
          <label class="title">Count: {{ state["count"] }}</label>
          <button :disabled="state['count'] == 0">-</button>
        </hbox>
        """,
        {"state": state},
    )
    assert node.type == "QHBoxLayout"
    assert node.props == {"spacing": 12, "contents_margins": (1, 2, 3, 4)}
    label, button = node.children
    assert label.type == "QLabel"
    assert label.props == {"object_name": "title", "text": "Count: 2"}
    assert button.type == "QPushButton"
    assert button.props["disabled"] is False


def test_v_if_chain_renders_selected_branch() -> None:
    state = reactive({"n": 1})
    template = """
    <vbox>
      <label v-if="state['n'] > 1">big</label>
      <label v-else-if="state['n'] == 1">one</label>
      <label v-else>zero</label>
    </vbox>
    """
    node = render_template(template, {"state": state})
    assert [child.props["text"] for child in node.children] == ["one"]

    state["n"] = 0
    node = render_template(template, {"state": state})
    assert [child.props["text"] for child in node.children] == ["zero"]

    state["n"] = 3
    node = render_template(template, {"state": state})
    assert [child.props["text"] for child in node.children] == ["big"]


def test_v_for_key_and_event_closure_binding() -> None:
    @dataclass
    class Item:
        id: int
        text: str
        done: bool = False

    state = reactive(
        {
            "items": [Item(1, "a"), Item(2, "b")],
            "removed": [],
        }
    )
    template = """
    <vbox>
      <frame v-for="(item, index) in state['items']" :key="item.id">
        <label>{{ index }}:{{ item.text }}</label>
        <button @click="state['removed'].append(item.id)">remove</button>
      </frame>
    </vbox>
    """
    node = render_template(template, {"state": state})
    frames = node.children
    assert [frame.key for frame in frames] == [1, 2]
    assert [
        frame.children[0].props["text"] for frame in frames
    ] == ["0:a", "1:b"]

    second_button = frames[1].children[1]
    second_button.props["on_clicked"]()
    assert state["removed"] == [2]


def test_v_model_lineedit_and_checkbox() -> None:
    @dataclass
    class Item:
        text: str
        done: bool = False

    state = reactive({"draft": "hello", "item": Item("task")})
    template = """
    <vbox>
      <lineedit v-model="state['draft']" placeholder="type" />
      <checkbox v-model="state['item'].done">{{ state['item'].text }}</checkbox>
    </vbox>
    """
    node = render_template(template, {"state": state})
    lineedit, checkbox = node.children
    assert lineedit.type == "QLineEdit"
    assert lineedit.props["text"] == "hello"
    assert lineedit.props["placeholder_text"] == "type"
    lineedit.props["on_text_changed"]("world")
    assert state["draft"] == "world"

    assert checkbox.type == "QCheckBox"
    assert checkbox.props["checked"] is False
    assert checkbox.props["text"] == "task"
    checkbox.props["on_toggled"](True)
    assert state['item'].done is True


def test_event_expression_callable_and_statement() -> None:
    state = reactive({"count": 0})
    namespace = {"state": state}

    def increment() -> None:
        state["count"] += 1

    namespace["increment"] = increment
    node = render_template(
        """
        <vbox>
          <button @click="increment">call</button>
          <button @click="state['count'] += 10">stmt</button>
          <button @click="lambda: increment()">lambda</button>
          <button @toggled="lambda checked: state.__setitem__('count', 100 if checked else 0)">evt</button>
        </vbox>
        """,
        namespace,
    )
    call_button, stmt_button, lambda_button, event_button = node.children
    call_button.props["on_clicked"](False)
    assert state["count"] == 1
    stmt_button.props["on_clicked"]()
    assert state["count"] == 11
    lambda_button.props["on_clicked"]()
    assert state["count"] == 12
    event_button.props["on_toggled"](True)
    assert state["count"] == 100


def test_template_syntax_errors() -> None:
    with pytest.raises(TemplateSyntaxError, match="Unclosed"):
        compile_template("<label>oops")
    with pytest.raises(TemplateSyntaxError, match="Unknown tag"):
        compile_template("<unknown />")
    with pytest.raises(TemplateSyntaxError, match="Invalid interpolation"):
        compile_template("<label>{{ 1 + }}</label>")
    with pytest.raises(TemplateSyntaxError, match="v-else"):
        compile_template("<label v-else>x</label>")
    with pytest.raises(TemplateSyntaxError, match="v-model"):
        compile_template('<label v-model="state.x">x</label>')
    with pytest.raises(TemplateSyntaxError, match="both text"):
        compile_template('<label text="a">b</label>')


def test_invoke_event_signature_matching() -> None:
    calls: list[tuple[object, ...]] = []

    def no_args() -> None:
        calls.append(())

    def one_arg(value: int) -> None:
        calls.append((value,))

    invoke_event(no_args, (True,))
    invoke_event(one_arg, (True,))
    invoke_event(lambda value=1: calls.append((value,)), ())
    assert calls == [(), (True,), (1,)]


def test_compile_sfc_and_mount_with_pyside6(qapp: Any, tmp_path: Path) -> None:
    sfc_path = tmp_path / "counter.pvue"
    sfc_path.write_text(
        """
<script setup>
from Vue import reactive

state = reactive({"count": 0, "draft": False})
def increment():
    state["count"] += 1
</script>

<template>
  <vbox spacing="8" contents-margins="12,12,12,12">
    <label class="count-label">Count: {{ state["count"] }}</label>
    <button @click="increment">+1</button>
    <checkbox v-model="state['draft']">Draft</checkbox>
  </vbox>
</template>

<style>
QLabel#count-label { color: rgb(1, 2, 3); }
</style>
""",
        encoding="utf-8",
    )

    window = QWidget()
    renderer = PySide6Renderer()
    handle = mount_sfc(sfc_path, window, renderer)
    layout = window.layout()
    assert layout is not None
    label = layout.itemAt(0).widget()
    button = layout.itemAt(1).widget()
    checkbox = layout.itemAt(2).widget()
    assert isinstance(label, QLabel)
    assert isinstance(button, QPushButton)
    assert isinstance(checkbox, QCheckBox)
    assert label.text() == "Count: 0"
    assert "rgb(1, 2, 3)" in window.styleSheet()

    button.click()
    assert label.text() == "Count: 1"

    checkbox.setChecked(True)
    assert checkbox.isChecked()

    handle.stop()
    renderer.unmount(window)


def test_example_todo_app_sfc_loads(qapp: Any) -> None:
    example = (
        Path(__file__).resolve().parent.parent
        / "examples"
        / "todo_app.pvue"
    )
    window = QWidget()
    renderer = PySide6Renderer()
    handle = mount_sfc(example, window, renderer)
    labels = [
        label.text() for label in window.findChildren(QLabel)
    ]
    assert "Today" in labels
    assert any(text.startswith("double = ") for text in labels)
    handle.stop()
    renderer.unmount(window)
