import sys
from dataclasses import dataclass

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget

from Vue import reactive
from Vue.renderer import PySide6Renderer, VHBoxLayout, VLabel


@dataclass
class State:
    message: str = "hello world."


def main() -> None:
    app = QApplication(sys.argv)

    state = reactive(State())
    window = QWidget()
    window.resize(320, 120)
    window.move(300, 300)
    window.setWindowTitle("pyvue demo")

    renderer = PySide6Renderer()
    renderer.mount(lambda: VHBoxLayout(VLabel(text=state.message)), window)

    window.show()
    QTimer.singleShot(3000, lambda: setattr(state, "message", "hello pyvue!"))

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
