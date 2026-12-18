from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_BLOCK_RE = re.compile(
    r"<(script|template|style)\b([^>]*)>(.*?)</\1\s*>",
    re.IGNORECASE | re.DOTALL,
)


@dataclass(frozen=True)
class SFC:
    script: str
    template: str
    style: str
    path: Path | None = None
    script_line: int = 1
    script_col: int = 0
    template_line: int = 1
    template_col: int = 0
    style_line: int = 1
    style_col: int = 0


@dataclass(frozen=True)
class _Block:
    content: str
    line: int
    col: int


def _line_col(source: str, offset: int) -> tuple[int, int]:
    line = source.count("\n", 0, offset) + 1
    last_newline = source.rfind("\n", 0, offset)
    col = offset - (last_newline + 1)
    return line, col


def _block_position(block: _Block) -> tuple[str, int, int]:
    leading_newlines = len(block.content) - len(block.content.lstrip("\n"))
    stripped = block.content.strip("\n")
    if leading_newlines:
        return stripped, block.line + leading_newlines, 0
    return stripped, block.line, block.col


def parse_sfc(source: str, *, path: Path | None = None) -> SFC:
    blocks: dict[str, _Block] = {}
    for match in _BLOCK_RE.finditer(source):
        kind = match.group(1).lower()
        if kind in blocks:
            raise ValueError(f"Duplicate <{kind}> block")
        line, col = _line_col(source, match.start(3))
        blocks[kind] = _Block(match.group(3), line, col)

    if "template" not in blocks:
        raise ValueError("Missing <template> block")

    if "script" in blocks:
        script, script_line, script_col = _block_position(blocks["script"])
    else:
        script, script_line, script_col = "", 1, 0

    if "style" in blocks:
        style, style_line, style_col = _block_position(blocks["style"])
    else:
        style, style_line, style_col = "", 1, 0

    template_block = blocks["template"]
    return SFC(
        script=script,
        template=template_block.content,
        style=style,
        path=path,
        script_line=script_line,
        script_col=script_col,
        template_line=template_block.line,
        template_col=template_block.col,
        style_line=style_line,
        style_col=style_col,
    )
