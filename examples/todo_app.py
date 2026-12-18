from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget

from Vue import EffectHandle, computed, reactive
from Vue.renderer import (
    PySide6Renderer,
    VChild,
    VElement,
    VHBoxLayout,
    VNode,
    VVBoxLayout,
)


@dataclass
class Todo:
    id: int
    text: str
    done: bool = False


@dataclass
class AppState:
    counter: int = 3
    draft: str = ""
    next_id: int = 1
    hide_completed: bool = False
    todos: list[Todo] = field(default_factory=list)


STYLESHEET = """
QWidget#root {
    background-color: #0e110f;
}
QLabel {
    color: #f4f1e8;
    font-family: "Noto Sans CJK SC";
    font-size: 13px;
}
QLabel#brand {
    color: #d7f26a;
    font-family: "DejaVu Sans Mono";
    font-size: 13px;
    font-weight: 700;
}
QLabel#title {
    color: #f5f2e8;
    font-family: "DejaVu Serif";
    font-size: 34px;
    font-weight: 700;
}
QLabel#displayNumber {
    color: #d7f26a;
    font-family: "DejaVu Serif";
    font-size: 86px;
    font-weight: 700;
}
QLabel#statBig {
    color: #f5f2e8;
    font-family: "DejaVu Serif";
    font-size: 30px;
    font-weight: 700;
}
QLabel#labelMuted {
    color: #8d998f;
    font-size: 12px;
}
QLabel#monoMuted {
    color: #7f8c82;
    font-family: "DejaVu Sans Mono";
    font-size: 12px;
}
QLabel#footerNote {
    color: #5d6a61;
    font-family: "DejaVu Sans Mono";
    font-size: 11px;
}
QLabel#emptyState {
    color: #7f8c82;
    font-size: 14px;
    padding: 18px 0;
}
QFrame#sidePanel {
    background-color: #161b17;
    border: 1px solid #1f2621;
    border-radius: 22px;
}
QFrame#divider {
    background-color: #28302a;
    border: none;
}
QFrame#taskRow {
    background-color: transparent;
    border: none;
    border-bottom: 1px solid #222a24;
}
QLineEdit {
    background-color: #161b17;
    border: 1px solid #2a332c;
    border-radius: 12px;
    padding: 0 14px;
    color: #f4f1e8;
    font-size: 14px;
    selection-background-color: #d7f26a;
    selection-color: #10140e;
}
QLineEdit:focus {
    border: 1px solid #d7f26a;
}
QPushButton#primary {
    background-color: #d7f26a;
    color: #10140e;
    border: none;
    border-radius: 12px;
    padding: 0 20px;
    font-size: 14px;
    font-weight: 700;
}
QPushButton#primary:hover {
    background-color: #e4fa8a;
}
QPushButton#primary:pressed {
    background-color: #c2df55;
}
QPushButton#secondary {
    background-color: transparent;
    color: #8d998f;
    border: none;
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 13px;
}
QPushButton#secondary:hover {
    color: #f4f1e8;
    background-color: #1a201b;
}
QPushButton#iconButton {
    background-color: transparent;
    color: #66736a;
    border: none;
    border-radius: 14px;
    font-size: 17px;
    padding: 0;
}
QPushButton#iconButton:hover {
    color: #ff9b8a;
    background-color: #241c1a;
}
QPushButton#roundButton {
    background-color: #202721;
    color: #f4f1e8;
    border: 1px solid #303a32;
    border-radius: 21px;
    font-size: 18px;
    font-weight: 600;
    padding: 0;
}
QPushButton#roundButton:hover {
    background-color: #29322b;
    border-color: #3d4a40;
}
QPushButton#roundAccent {
    background-color: #d7f26a;
    color: #10140e;
    border: none;
    border-radius: 21px;
    font-size: 19px;
    font-weight: 700;
    padding: 0;
}
QPushButton#roundAccent:hover {
    background-color: #e4fa8a;
}
QPushButton#roundAccent:pressed {
    background-color: #c2df55;
}
QCheckBox#taskCheck {
    color: #eae8df;
    font-size: 14px;
    spacing: 12px;
    padding: 0;
}
QCheckBox#taskCheck:checked {
    color: #77847b;
}
QCheckBox#taskCheck::indicator {
    width: 20px;
    height: 20px;
    border-radius: 10px;
    border: 2px solid #3b463e;
    background-color: transparent;
}
QCheckBox#taskCheck::indicator:hover {
    border-color: #d7f26a;
}
QCheckBox#taskCheck::indicator:checked {
    background-color: #d7f26a;
    border-color: #d7f26a;
}
QCheckBox#filterCheck {
    color: #95a198;
    font-size: 13px;
    spacing: 8px;
    padding: 0;
}
QCheckBox#filterCheck::indicator {
    width: 16px;
    height: 16px;
    border-radius: 5px;
    border: 2px solid #3b463e;
    background-color: transparent;
}
QCheckBox#filterCheck::indicator:checked {
    background-color: #d7f26a;
    border-color: #d7f26a;
}
QProgressBar {
    background-color: #262e28;
    border: none;
    border-radius: 3px;
}
QProgressBar::chunk {
    background-color: #d7f26a;
    border-radius: 3px;
}
"""


def build_state() -> AppState:
    return AppState(
        counter=3,
        todos=[
            Todo(1, "Review the reactivity diff", done=True),
            Todo(2, "Write PySide6 renderer docs", done=False),
            Todo(3, "Add keyed list demo", done=True),
            Todo(4, "Polish the example app", done=False),
        ],
        next_id=5,
    )


def create_window(state: AppState) -> tuple[QWidget, EffectHandle[None]]:
    total = computed(lambda: len(state.todos))
    completed = computed(lambda: sum(1 for todo in state.todos if todo.done))
    remaining = computed(lambda: total.value - completed.value)
    double_counter = computed(lambda: state.counter * 2)

    def visible_todos() -> list[Todo]:
        if state.hide_completed:
            return [todo for todo in state.todos if not todo.done]
        return list(state.todos)

    def add_todo() -> None:
        text = state.draft.strip()
        if not text:
            return
        state.todos.append(Todo(state.next_id, text))
        state.next_id += 1
        state.draft = ""

    def remove_todo(todo_id: int) -> None:
        for todo in state.todos:
            if todo.id == todo_id:
                state.todos.remove(todo)
                break

    def clear_completed() -> None:
        state.todos[:] = [todo for todo in state.todos if not todo.done]

    def reverse_todos() -> None:
        state.todos.reverse()

    def task_row(todo: Todo) -> VNode:
        def on_toggled(checked: bool, todo_id: int = todo.id) -> None:
            for item in state.todos:
                if item.id == todo_id:
                    item.done = checked
                    break

        return VElement(
            "QFrame",
            VHBoxLayout(
                VElement(
                    "QCheckBox",
                    text=todo.text,
                    checked=todo.done,
                    object_name="taskCheck",
                    on_toggled=on_toggled,
                ),
                VElement(
                    "QPushButton",
                    text="×",
                    object_name="iconButton",
                    tool_tip="Remove task",
                    fixed_width=28,
                    fixed_height=28,
                    on_clicked=lambda todo_id=todo.id: remove_todo(todo_id),
                ),
                spacing=8,
                contents_margins=(0, 9, 0, 9),
            ),
            object_name="taskRow",
            key=todo.id,
        )

    def view() -> VNode:
        side_panel = VElement(
            "QFrame",
            VVBoxLayout(
                VElement("QLabel", text="pyvue", object_name="brand"),
                VVBoxLayout(
                    VElement("QLabel", text="counter", object_name="labelMuted"),
                    VElement(
                        "QLabel",
                        text=str(state.counter),
                        object_name="displayNumber",
                    ),
                    VHBoxLayout(
                        VElement(
                            "QPushButton",
                            text="−",
                            object_name="roundButton",
                            fixed_width=42,
                            fixed_height=42,
                            on_clicked=lambda: setattr(
                                state, "counter", state.counter - 1
                            ),
                        ),
                        VElement(
                            "QPushButton",
                            text="+",
                            object_name="roundAccent",
                            fixed_width=42,
                            fixed_height=42,
                            on_clicked=lambda: setattr(
                                state, "counter", state.counter + 1
                            ),
                        ),
                        spacing=10,
                        contents_margins=(0, 2, 0, 0),
                    ),
                    VElement(
                        "QLabel",
                        text=f"double = {double_counter.value}",
                        object_name="monoMuted",
                    ),
                    spacing=4,
                    contents_margins=(0, 0, 0, 0),
                ),
                VElement(
                    "QFrame",
                    object_name="divider",
                    fixed_height=1,
                ),
                VVBoxLayout(
                    VElement("QLabel", text="progress", object_name="labelMuted"),
                    VElement(
                        "QLabel",
                        text=f"{completed.value} / {total.value}",
                        object_name="statBig",
                    ),
                    VElement(
                        "QProgressBar",
                        value=(
                            0
                            if total.value == 0
                            else int(completed.value * 100 / total.value)
                        ),
                        text_visible=False,
                        fixed_height=6,
                    ),
                    VElement(
                        "QLabel",
                        text=f"{remaining.value} tasks remaining",
                        object_name="labelMuted",
                    ),
                    spacing=6,
                    contents_margins=(0, 0, 0, 0),
                ),
                VElement("QWidget", expand=True),
                VElement(
                    "QLabel",
                    text="reactive state · pyside6",
                    object_name="footerNote",
                ),
                spacing=18,
                contents_margins=(24, 24, 24, 24),
            ),
            object_name="sidePanel",
            fixed_width=272,
        )

        todos = visible_todos()
        task_rows: list[VChild] = [task_row(todo) for todo in todos]
        if not task_rows:
            task_rows = [
                VElement(
                    "QLabel",
                    text="No tasks here. Add one above.",
                    object_name="emptyState",
                )
            ]

        right_column = VVBoxLayout(
            VHBoxLayout(
                VElement("QLabel", text="Today", object_name="title"),
                VElement("QWidget", expand=True),
                VElement(
                    "QLabel",
                    text=datetime.now().strftime("%a, %d %b"),
                    object_name="monoMuted",
                ),
                spacing=10,
                contents_margins=(0, 0, 0, 0),
            ),
            VHBoxLayout(
                VElement(
                    "QLineEdit",
                    text=state.draft,
                    placeholder_text="What needs doing?",
                    fixed_height=44,
                    on_text_changed=lambda text: setattr(
                        state, "draft", text
                    ),
                ),
                VElement(
                    "QPushButton",
                    text="Add task",
                    object_name="primary",
                    fixed_height=44,
                    on_clicked=add_todo,
                ),
                spacing=10,
                contents_margins=(0, 0, 0, 0),
            ),
            VVBoxLayout(
                *task_rows,
                spacing=0,
                contents_margins=(0, 0, 0, 0),
            ),
            VElement("QWidget", expand=True),
            VHBoxLayout(
                VElement(
                    "QCheckBox",
                    text="Hide completed",
                    checked=state.hide_completed,
                    object_name="filterCheck",
                    on_toggled=lambda checked: setattr(
                        state, "hide_completed", bool(checked)
                    ),
                ),
                VElement("QWidget", expand=True),
                VElement(
                    "QPushButton",
                    text="Reverse",
                    object_name="secondary",
                    on_clicked=reverse_todos,
                ),
                VElement(
                    "QPushButton",
                    text="Clear completed",
                    object_name="secondary",
                    on_clicked=clear_completed,
                ),
                spacing=6,
                contents_margins=(0, 4, 0, 0),
            ),
            spacing=16,
            contents_margins=(0, 0, 0, 0),
        )

        return VHBoxLayout(
            side_panel,
            right_column,
            spacing=28,
            contents_margins=(28, 28, 28, 28),
        )

    window = QWidget()
    window.setObjectName("root")
    window.setWindowTitle("PyVue Tasks")
    window.resize(880, 480)
    window.setStyleSheet(STYLESHEET)

    renderer = PySide6Renderer()
    handle = renderer.mount(view, window)

    return window, handle


def main() -> None:
    parser = argparse.ArgumentParser(description="PyVue PySide6 example app")
    parser.add_argument(
        "--screenshot",
        type=Path,
        help="render the window to a PNG file and exit",
    )
    args = parser.parse_args()

    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")

    state = reactive(build_state())
    window, handle = create_window(state)
    window.show()

    if args.screenshot is not None:
        target = args.screenshot

        def capture() -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            window.grab().save(str(target))
            app.quit()

        QTimer.singleShot(300, capture)

    exit_code = app.exec()
    handle.stop()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
