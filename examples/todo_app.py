from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget

from Vue.sfc import mount_sfc


def main() -> None:
    parser = argparse.ArgumentParser(description="PyVue .pvue example app")
    parser.add_argument(
        "--screenshot",
        type=Path,
        help="render the window to a PNG file and exit",
    )
    args = parser.parse_args()

    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")

    window = QWidget()
    window.setObjectName("root")
    window.setWindowTitle("PyVue Tasks")
    window.resize(880, 480)

    handle = mount_sfc(Path(__file__).with_name("todo_app.pvue"), window)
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
