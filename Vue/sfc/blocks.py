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


def parse_sfc(source: str, *, path: Path | None = None) -> SFC:
    blocks: dict[str, str] = {}
    for match in _BLOCK_RE.finditer(source):
        kind = match.group(1).lower()
        if kind in blocks:
            raise ValueError(f"Duplicate <{kind}> block")
        blocks[kind] = match.group(3)

    if "template" not in blocks:
        raise ValueError("Missing <template> block")

    return SFC(
        script=blocks.get("script", "").strip("\n"),
        template=blocks["template"],
        style=blocks.get("style", "").strip("\n"),
        path=path,
    )
