from __future__ import annotations

import sys
import types
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QWidget

from ..reactivity.core import EffectHandle
from ..renderer.pyside6 import PySide6Renderer
from .blocks import SFC, parse_sfc
from .template import CompiledTemplate, compile_template


@dataclass
class SFCComponent:
    sfc: SFC
    template: CompiledTemplate
    path: Path | None = None

    def mount(
        self,
        container: QWidget,
        renderer: PySide6Renderer | None = None,
    ) -> EffectHandle[None]:
        filename = (
            str(self.path) if self.path is not None else "<pvue>"
        )
        module_name = f"__pvue_sfc_{id(self)}_{id(container)}__"
        module = types.ModuleType(module_name)
        module.__file__ = filename
        namespace: dict[str, Any] = module.__dict__
        sys.modules[module_name] = module
        exec(compile(self.sfc.script, filename, "exec"), namespace)
        render = self.template.bind(namespace)
        if self.sfc.style:
            container.setStyleSheet(self.sfc.style)
        actual_renderer = (
            renderer if renderer is not None else PySide6Renderer()
        )
        return actual_renderer.mount(render, container)


def compile_sfc(
    source: str, *, path: Path | None = None
) -> SFCComponent:
    sfc = parse_sfc(source, path=path)
    return SFCComponent(
        sfc=sfc,
        template=compile_template(sfc.template),
        path=path,
    )


def load_sfc(path: str | Path) -> SFCComponent:
    file_path = Path(path)
    source = file_path.read_text(encoding="utf-8")
    return compile_sfc(source, path=file_path)


def mount_sfc(
    path: str | Path,
    container: QWidget,
    renderer: PySide6Renderer | None = None,
) -> EffectHandle[None]:
    return load_sfc(path).mount(container, renderer)
