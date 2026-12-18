from __future__ import annotations

import ast
import bisect
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

from .blocks import SFC, parse_sfc
from .template import (
    _INTERP_RE,
    ElementNode,
    Node,
    TemplateSyntaxError,
    TextNode,
    _classify_event_expr,
    _has_attr,
    _offset_to_pos,
    _parse_v_for,
    _require_attr_value,
    _strip_attrs,
    compile_template,
    parse_template,
)

Severity = Literal["error", "warning", "note"]
CheckerName = Literal["mypy", "pyright", "basedpyright"]
VALID_CHECKERS: tuple[CheckerName, ...] = ("mypy", "pyright", "basedpyright")

_SEVERITY_ORDER: dict[Severity, int] = {
    "error": 0,
    "warning": 1,
    "note": 2,
}

_MODEL_SAMPLES: dict[str, str] = {
    "lineedit": '""',
    "checkbox": "True",
    "radiobutton": "True",
    "slider": "0",
    "spinbox": "0",
}

_MYPY_DIAGNOSTIC_RE = re.compile(
    r"^(?P<file>.+?):(?P<line>\d+)(?::(?P<col>\d+))?: "
    r"(?P<severity>error|warning|note): (?P<message>.*)$"
)
_MYPY_CODE_RE = re.compile(r"\s{2}\[([a-z0-9-]+)\]$")


class CheckError(Exception):
    pass


class CheckerUnavailable(CheckError):
    pass


@dataclass(frozen=True)
class Diagnostic:
    path: Path
    line: int
    column: int
    severity: Severity
    message: str
    code: str | None = None

    def format(self, *, cwd: Path | None = None) -> str:
        display = self.path
        if cwd is not None:
            try:
                display = self.path.resolve().relative_to(cwd.resolve())
            except ValueError:
                display = self.path
        suffix = f"  [{self.code}]" if self.code else ""
        return (
            f"{display}:{self.line}:{self.column}: "
            f"{self.severity}: {self.message}{suffix}"
        )


@dataclass(frozen=True)
class SourceSpan:
    line: int
    column: int


@dataclass(frozen=True)
class _Chunk:
    gen_start: int
    gen_end: int
    text: str
    span: SourceSpan | None
    mode: Literal["none", "exact", "start"]


class _SourceMapBuilder:
    """Build generated text from generated and source-backed segments.

    This follows the same idea as muggle-string: generated code is a sequence
    of generated strings and kept source ranges, so every generated offset can
    be mapped back to the original source.
    """

    def __init__(self) -> None:
        self._parts: list[str] = []
        self._chunks: list[_Chunk] = []
        self._length = 0

    @property
    def length(self) -> int:
        return self._length

    def _add(
        self,
        text: str,
        span: SourceSpan | None,
        mode: Literal["none", "exact", "start"],
    ) -> None:
        if not text:
            return
        end = self._length + len(text)
        self._chunks.append(
            _Chunk(self._length, end, text, span, mode)
        )
        self._parts.append(text)
        self._length = end

    def append_generated(self, text: str) -> None:
        self._add(text, None, "none")

    def append_source(self, text: str, line: int, column: int) -> None:
        self._add(text, SourceSpan(line, column), "exact")

    def append_mapped_generated(
        self, text: str, line: int, column: int
    ) -> None:
        self._add(text, SourceSpan(line, column), "start")

    def extend(self, other: _SourceMapBuilder) -> None:
        base = self._length
        for chunk in other._chunks:
            self._chunks.append(
                _Chunk(
                    chunk.gen_start + base,
                    chunk.gen_end + base,
                    chunk.text,
                    chunk.span,
                    chunk.mode,
                )
            )
        self._parts.extend(other._parts)
        self._length += other._length

    def build(self, path: Path) -> VirtualSource:
        return VirtualSource(
            path=path,
            code="".join(self._parts),
            chunks=list(self._chunks),
        )


@dataclass
class VirtualSource:
    path: Path
    code: str
    chunks: list[_Chunk]
    _line_starts: list[int] = field(init=False, repr=False)
    _chunk_starts: list[int] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        line_starts = [0]
        for index, char in enumerate(self.code):
            if char == "\n":
                line_starts.append(index + 1)
        self._line_starts = line_starts
        self._chunk_starts = [chunk.gen_start for chunk in self.chunks]

    def map_position(self, line: int, column: int) -> tuple[int, int]:
        """Map a generated (1-based line, 0-based column) to the source."""
        if not self.code or not self.chunks:
            return 1, 0
        line_index = min(max(line, 1), len(self._line_starts)) - 1
        offset = self._line_starts[line_index] + max(column, 0)
        if offset >= len(self.code):
            offset = len(self.code) - 1
        chunk_index = bisect.bisect_right(self._chunk_starts, offset) - 1
        if chunk_index < 0:
            return 1, 0
        chunk = self.chunks[chunk_index]
        if offset >= chunk.gen_end or chunk.span is None:
            return 1, 0
        if chunk.mode == "start":
            return chunk.span.line, chunk.span.column
        local = offset - chunk.gen_start
        return _offset_to_pos(
            chunk.text, local, chunk.span.line, chunk.span.column
        )


def _template_to_sfc(sfc: SFC, line: int, col: int) -> tuple[int, int]:
    if line <= 1:
        return sfc.template_line, sfc.template_col + col
    return sfc.template_line + line - 1, col


def _attr_expr_info(
    node: ElementNode, name: str
) -> tuple[str, int, int] | None:
    for index, (key, raw_value) in enumerate(node.attrs):
        if key != name:
            continue
        value = raw_value or ""
        stripped = value.strip()
        leading = len(value) - len(value.lstrip())
        if index < len(node.attr_positions):
            base_line, base_col = node.attr_positions[index]
        else:
            base_line, base_col = node.line, node.col
        line, col = _offset_to_pos(value, leading, base_line, base_col)
        return stripped, line, col
    return None


def _ast_offset(source: str, line: int, col: int) -> int:
    if line <= 1:
        return col
    current = 1
    position = 0
    while current < line:
        next_newline = source.find("\n", position)
        if next_newline == -1:
            return len(source)
        position = next_newline + 1
        current += 1
    return position + col


def _v_for_parts(
    value: str, line: int
) -> tuple[str, str, int, int, list[str]]:
    target_src, _iter_src, names, arity = _parse_v_for(value, line)
    synthetic = f"for {value}:\n    pass\n"
    try:
        module = ast.parse(synthetic, mode="exec")
    except SyntaxError as exc:
        raise TemplateSyntaxError(
            f"Invalid v-for expression {value!r}: {exc.msg}", line
        ) from exc
    for_node = cast(ast.For, module.body[0])
    iter_node = for_node.iter
    start = _ast_offset(synthetic, iter_node.lineno, iter_node.col_offset)
    end_line = iter_node.end_lineno or iter_node.lineno
    end_col = (
        iter_node.end_col_offset
        if iter_node.end_col_offset is not None
        else iter_node.col_offset
    )
    end = _ast_offset(synthetic, end_line, end_col)
    iter_text = synthetic[start:end]
    iter_offset = start - len("for ")
    return target_src, iter_text, iter_offset, arity, names


def _references_identifier(source: str, name: str) -> bool:
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError:
        return name in source
    return any(
        isinstance(node, ast.Name) and node.id == name
        for node in ast.walk(tree)
    )


class _TemplateCheckEmitter:
    def __init__(self, sfc: SFC) -> None:
        self.sfc = sfc
        self.builder = _SourceMapBuilder()
        self.uses_iterate = False
        self.uses_expr = False
        self.uses_event = False

    def emit(self) -> None:
        nodes = parse_template(self.sfc.template)
        self._emit_nodes(nodes, 1)

    def _sfc_pos(self, line: int, col: int) -> tuple[int, int]:
        return _template_to_sfc(self.sfc, line, col)

    def _emit_expr(
        self, expr: str, indent: int, line: int, col: int
    ) -> None:
        self.uses_expr = True
        if _references_identifier(expr, "event"):
            self.uses_event = True
        self.builder.append_mapped_generated(
            "    " * indent + "__pvue_check_expr(", line, col
        )
        self.builder.append_source(expr, line, col)
        self.builder.append_mapped_generated(")\n", line, col)

    def _emit_event_expression(
        self, expr: str, indent: int, line: int, col: int
    ) -> None:
        if _references_identifier(expr, "event"):
            self.uses_event = True
        try:
            tree = ast.parse(expr, mode="eval")
        except SyntaxError:
            self._emit_expr(expr, indent, line, col)
            return
        if isinstance(tree.body, ast.Call):
            self.builder.append_generated("    " * indent)
            self.builder.append_source(expr, line, col)
            self.builder.append_generated("\n")
            return
        self._emit_expr(expr, indent, line, col)

    def _emit_condition(
        self, keyword: str, expr: str, indent: int, line: int, col: int
    ) -> None:
        if _references_identifier(expr, "event"):
            self.uses_event = True
        self.builder.append_mapped_generated(
            "    " * indent + f"{keyword} (", line, col
        )
        self.builder.append_source(expr, line, col)
        self.builder.append_mapped_generated("):\n", line, col)

    def _emit_assignment(
        self, target: str, sample: str, indent: int, line: int, col: int
    ) -> None:
        if _references_identifier(target, "event"):
            self.uses_event = True
        self.builder.append_generated("    " * indent)
        self.builder.append_source(target, line, col)
        self.builder.append_mapped_generated(" = ", line, col)
        self.builder.append_mapped_generated(sample, line, col)
        self.builder.append_mapped_generated("\n", line, col)

    def _emit_statements(
        self, source: str, indent: int, line: int, col: int
    ) -> None:
        if _references_identifier(source, "event"):
            self.uses_event = True
        raw_lines = source.split("\n")
        first = raw_lines[0]
        base_indent = len(first) - len(first.lstrip())
        indent_text = "    " * indent
        for index, raw_line in enumerate(raw_lines):
            if not raw_line.strip():
                continue
            if len(raw_line) >= base_indent:
                content = raw_line[base_indent:]
            else:
                content = raw_line.lstrip()
            content = content.rstrip()
            self.builder.append_generated(indent_text)
            if index == 0:
                self.builder.append_source(
                    content, line, col + base_indent
                )
            else:
                self.builder.append_source(
                    content, line + index, base_indent
                )
            self.builder.append_generated("\n")

    def _emit_text_node(self, node: TextNode, indent: int) -> None:
        raw = node.raw if node.raw else node.text
        for match in _INTERP_RE.finditer(raw):
            expr_raw = match.group(1)
            expr = expr_raw.strip()
            if not expr:
                continue
            leading = len(expr_raw) - len(expr_raw.lstrip())
            offset = match.start(1) + leading
            tpl_line, tpl_col = _offset_to_pos(
                raw, offset, node.line, node.col
            )
            sfc_line, sfc_col = self._sfc_pos(tpl_line, tpl_col)
            self._emit_expr(expr, indent, sfc_line, sfc_col)

    def _emit_attr_interpolations(
        self, value: str, base_line: int, base_col: int, indent: int
    ) -> None:
        for match in _INTERP_RE.finditer(value):
            expr_raw = match.group(1)
            expr = expr_raw.strip()
            if not expr:
                continue
            leading = len(expr_raw) - len(expr_raw.lstrip())
            offset = match.start(1) + leading
            tpl_line, tpl_col = _offset_to_pos(
                value, offset, base_line, base_col
            )
            sfc_line, sfc_col = self._sfc_pos(tpl_line, tpl_col)
            self._emit_expr(expr, indent, sfc_line, sfc_col)

    def _emit_nodes(self, nodes: list[Node], indent: int) -> None:
        index = 0
        while index < len(nodes):
            node = nodes[index]
            if isinstance(node, TextNode):
                self._emit_text_node(node, indent)
                index += 1
                continue
            if _has_attr(node, "v-else-if") or _has_attr(node, "v-else"):
                index += 1
                continue
            if _has_attr(node, "v-if"):
                chain: list[tuple[ElementNode, str | None]] = []
                first_condition = _require_attr_value(
                    node, "v-if", node.line
                )
                chain.append((node, first_condition))
                index += 1
                while index < len(nodes):
                    sibling = nodes[index]
                    if isinstance(sibling, ElementNode) and _has_attr(
                        sibling, "v-else-if"
                    ):
                        condition = _require_attr_value(
                            sibling, "v-else-if", sibling.line
                        )
                        chain.append((sibling, condition))
                        index += 1
                        continue
                    if isinstance(sibling, ElementNode) and _has_attr(
                        sibling, "v-else"
                    ):
                        chain.append((sibling, None))
                        index += 1
                        break
                    break
                self._emit_if_chain(chain, indent)
                continue
            self._emit_node_body(node, indent)
            index += 1

    def _emit_if_chain(
        self, chain: list[tuple[ElementNode, str | None]], indent: int
    ) -> None:
        for branch_index, (node, condition) in enumerate(chain):
            stripped = _strip_attrs(
                node, {"v-if", "v-else-if", "v-else"}
            )
            if condition is None:
                self.builder.append_generated(
                    "    " * indent + "else:\n"
                )
            else:
                attr_name = (
                    "v-if" if branch_index == 0 else "v-else-if"
                )
                info = _attr_expr_info(node, attr_name)
                if info is None:
                    expr, line, col = condition, node.line, node.col
                else:
                    expr, tpl_line, tpl_col = info
                    line, col = self._sfc_pos(tpl_line, tpl_col)
                keyword = "if" if branch_index == 0 else "elif"
                self._emit_condition(
                    keyword, expr, indent, line, col
                )
            before = self.builder.length
            self._emit_node_body(stripped, indent + 1)
            if self.builder.length == before:
                self.builder.append_generated(
                    "    " * (indent + 1) + "pass\n"
                )

    def _emit_node_body(self, node: ElementNode, indent: int) -> None:
        if _has_attr(node, "v-for"):
            info = _attr_expr_info(node, "v-for")
            if info is None:
                return
            value, tpl_line, tpl_col = info
            (
                target_src,
                iter_text,
                iter_offset,
                arity,
                names,
            ) = _v_for_parts(value, node.line)
            iter_line, iter_col = _offset_to_pos(
                value, iter_offset, tpl_line, tpl_col
            )
            sfc_line, sfc_col = self._sfc_pos(iter_line, iter_col)
            self.uses_iterate = True
            self.builder.append_mapped_generated(
                "    " * indent
                + f"for {target_src} in __pvue_check_iterate(",
                sfc_line,
                sfc_col,
            )
            self.builder.append_source(iter_text, sfc_line, sfc_col)
            self.builder.append_mapped_generated(
                f", {arity}):\n", sfc_line, sfc_col
            )
            if len(names) == 1:
                names_expr = names[0]
            else:
                names_expr = "(" + ", ".join(names) + ")"
            self.builder.append_generated(
                "    " * (indent + 1) + f"_ = {names_expr}\n"
            )
            before = self.builder.length
            stripped = _strip_attrs(node, {"v-for"})
            self._emit_element(stripped, indent + 1)
            if self.builder.length == before:
                self.builder.append_generated(
                    "    " * (indent + 1) + "pass\n"
                )
            return
        self._emit_element(node, indent)

    def _emit_element(self, node: ElementNode, indent: int) -> None:
        for index, (name, raw_value) in enumerate(node.attrs):
            lower_name = name.lower()
            if lower_name in (
                "v-if",
                "v-else-if",
                "v-else",
                "v-for",
            ):
                continue
            value = raw_value or ""
            if index < len(node.attr_positions):
                base_line, base_col = node.attr_positions[index]
            else:
                base_line, base_col = node.line, node.col
            stripped = value.strip()
            leading = len(value) - len(value.lstrip())
            tpl_line, tpl_col = _offset_to_pos(
                value, leading, base_line, base_col
            )
            sfc_line, sfc_col = self._sfc_pos(tpl_line, tpl_col)
            if lower_name == "v-model":
                sample = _MODEL_SAMPLES.get(node.tag, "None")
                self._emit_assignment(
                    stripped, sample, indent, sfc_line, sfc_col
                )
                continue
            if lower_name.startswith("v-bind:") or lower_name.startswith(
                ":"
            ):
                if stripped:
                    self._emit_expr(
                        stripped, indent, sfc_line, sfc_col
                    )
                continue
            if lower_name.startswith("v-on:") or lower_name.startswith(
                "@"
            ):
                if not stripped:
                    continue
                if _classify_event_expr(stripped, node.line):
                    self._emit_event_expression(
                        stripped, indent, sfc_line, sfc_col
                    )
                else:
                    self._emit_statements(
                        stripped, indent, sfc_line, sfc_col
                    )
                continue
            if lower_name.startswith("v-"):
                continue
            if "{{" in value:
                self._emit_attr_interpolations(
                    value, base_line, base_col, indent
                )
        self._emit_nodes(node.children, indent)


def generate_virtual_source(
    sfc: SFC, path: Path | None = None
) -> VirtualSource:
    compile_template(sfc.template)
    emitter = _TemplateCheckEmitter(sfc)
    emitter.emit()

    builder = _SourceMapBuilder()
    if sfc.script:
        builder.append_source(sfc.script, sfc.script_line, sfc.script_col)
        builder.append_generated("\n\n")

    imports: list[str] = []
    if emitter.uses_expr:
        imports.append("check_expression as __pvue_check_expr")
    if emitter.uses_iterate:
        imports.append("iterate_v_for as __pvue_check_iterate")
    if imports:
        builder.append_generated(
            "from Vue.sfc.runtime import "
            + ", ".join(imports)
            + "\n"
        )
    if emitter.uses_event:
        builder.append_generated(
            "from typing import Any as __pvue_check_Any\n"
        )
    builder.append_generated("def __pvue_check_template__() -> None:\n")
    if emitter.uses_event:
        builder.append_generated(
            "    event: __pvue_check_Any = None\n"
        )
    if emitter.builder.length:
        builder.extend(emitter.builder)
    else:
        builder.append_generated("    pass\n")

    resolved_path = (
        path if path is not None else (sfc.path or Path("<pvue>"))
    )
    return builder.build(resolved_path)


def _iter_pvue_files(directory: Path) -> Iterator[Path]:
    for root, dirs, files in os.walk(directory):
        dirs[:] = sorted(
            name
            for name in dirs
            if not name.startswith(".")
            and name not in {"node_modules", "__pycache__", "venv"}
        )
        root_path = Path(root)
        for filename in sorted(files):
            if filename.endswith(".pvue"):
                yield root_path / filename


def _collect_pvue_files(
    paths: Sequence[Path], base: Path
) -> list[Path]:
    result: list[Path] = []
    seen: set[Path] = set()
    for raw_path in paths:
        path = raw_path if raw_path.is_absolute() else base / raw_path
        if not path.exists():
            raise CheckError(f"Path does not exist: {raw_path}")
        if path.is_file():
            if path.suffix != ".pvue":
                raise CheckError(f"Not a .pvue file: {raw_path}")
            candidates = [path]
        else:
            candidates = list(_iter_pvue_files(path))
        for candidate in candidates:
            resolved = candidate.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            result.append(candidate)
    return sorted(result, key=lambda item: str(item))


def _prepare_virtual_sources(
    files: list[Path],
) -> tuple[list[VirtualSource], list[Diagnostic]]:
    sources: list[VirtualSource] = []
    diagnostics: list[Diagnostic] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
            sfc = parse_sfc(text, path=path)
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            diagnostics.append(
                Diagnostic(path, 1, 1, "error", str(exc))
            )
            continue
        try:
            virtual = generate_virtual_source(sfc, path)
        except TemplateSyntaxError as exc:
            tpl_line = exc.line or 1
            if tpl_line <= 1:
                sfc_line = sfc.template_line
                column = sfc.template_col + 1
            else:
                sfc_line = sfc.template_line + tpl_line - 1
                column = 1
            diagnostics.append(
                Diagnostic(
                    path, sfc_line, column, "error", exc.message
                )
            )
            continue
        except ValueError as exc:
            diagnostics.append(
                Diagnostic(path, 1, 1, "error", str(exc))
            )
            continue
        sources.append(virtual)
    return sources, diagnostics


def _load_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as file:
            data = tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    return data


def _detect_checker_config(cwd: Path) -> CheckerName | None:
    for directory in (cwd, *cwd.parents):
        if (directory / "pyrightconfig.json").is_file():
            return "pyright"
        pyproject = directory / "pyproject.toml"
        if pyproject.is_file():
            data = _load_toml(pyproject)
            tool = data.get("tool")
            if isinstance(tool, dict):
                if "basedpyright" in tool:
                    return "basedpyright"
                if "pyright" in tool:
                    return "pyright"
                if "mypy" in tool:
                    return "mypy"
        if (directory / "mypy.ini").is_file() or (
            directory / ".mypy.ini"
        ).is_file():
            return "mypy"
        setup_cfg = directory / "setup.cfg"
        if setup_cfg.is_file():
            try:
                content = setup_cfg.read_text(
                    encoding="utf-8", errors="ignore"
                )
            except OSError:
                content = ""
            if "[mypy]" in content:
                return "mypy"
    return None


def _mypy_command() -> list[str] | None:
    if importlib.util.find_spec("mypy") is not None:
        return [sys.executable, "-m", "mypy"]
    executable = shutil.which("mypy")
    if executable is not None:
        return [executable]
    return None


def resolve_checker(requested: str, cwd: Path) -> CheckerName:
    if requested == "auto":
        detected = _detect_checker_config(cwd)
        if detected is not None:
            return detected
        if _mypy_command() is not None:
            return "mypy"
        if shutil.which("pyright") is not None:
            return "pyright"
        if shutil.which("basedpyright") is not None:
            return "basedpyright"
        raise CheckerUnavailable(
            "No type checker found. Install mypy "
            "(`uv add --dev mypy`) or pyright/basedpyright, "
            "or pass --checker."
        )
    if requested in VALID_CHECKERS:
        return requested
    raise CheckError(
        f"Unknown checker {requested!r}; expected auto, mypy, "
        "pyright, or basedpyright"
    )


def _split_mypy_code(message: str) -> tuple[str, str | None]:
    match = _MYPY_CODE_RE.search(message)
    if match is None:
        return message, None
    return message[: match.start()].rstrip(), match.group(1)


def _parse_mypy_output(
    output: str, source: VirtualSource, cwd: Path
) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    source_resolved = source.path.resolve()
    for raw_line in output.splitlines():
        line = raw_line.strip("\r")
        match = _MYPY_DIAGNOSTIC_RE.match(line)
        if match is None:
            continue
        reported_path = Path(match.group("file"))
        if not reported_path.is_absolute():
            reported_path = cwd / reported_path
        if reported_path.resolve() != source_resolved:
            continue
        line_no = int(match.group("line"))
        col_group = match.group("col")
        gen_col = int(col_group) - 1 if col_group is not None else 0
        src_line, src_col = source.map_position(
            line_no, max(gen_col, 0)
        )
        severity_raw = match.group("severity")
        if severity_raw == "error":
            severity: Severity = "error"
        elif severity_raw == "warning":
            severity = "warning"
        else:
            severity = "note"
        message, code = _split_mypy_code(match.group("message"))
        diagnostics.append(
            Diagnostic(
                path=source.path,
                line=src_line,
                column=src_col + 1,
                severity=severity,
                message=message,
                code=code,
            )
        )
    return diagnostics


def _run_mypy(
    sources: list[VirtualSource], cwd: Path
) -> list[Diagnostic]:
    command = _mypy_command()
    if command is None:
        raise CheckerUnavailable(
            "mypy is not installed. Install it with "
            "`uv add --dev mypy` or run with --checker pyright."
        )
    diagnostics: list[Diagnostic] = []
    with tempfile.TemporaryDirectory(
        prefix="pvue-check-"
    ) as tmp_dir:
        tmp_path = Path(tmp_dir)
        for index, source in enumerate(sources):
            shadow_path = tmp_path / f"shadow_{index}.py"
            shadow_path.write_text(source.code, encoding="utf-8")
            source_path = source.path.resolve()
            command_args = [
                *command,
                "--python-executable",
                sys.executable,
                "--shadow-file",
                str(source_path),
                str(shadow_path),
                "--show-column-numbers",
                "--show-error-codes",
                "--no-color-output",
                "--hide-error-context",
                "--no-error-summary",
                "--no-pretty",
                str(source_path),
            ]
            completed = subprocess.run(
                command_args,
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            output = completed.stdout + completed.stderr
            parsed = _parse_mypy_output(output, source, cwd)
            if not parsed and completed.returncode not in (0, 1):
                raise CheckError(
                    f"mypy failed for {source.path}:\n"
                    f"{output.strip()}"
                )
            diagnostics.extend(parsed)
    return diagnostics


def _merge_pyright_dicts(
    base: dict[str, Any], override: dict[str, Any]
) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        existing = merged.get(key)
        if isinstance(existing, dict) and isinstance(value, dict):
            merged[key] = _merge_pyright_dicts(existing, value)
        else:
            merged[key] = value
    return merged


def _absolutize_pyright_paths(
    settings: dict[str, Any], base: Path
) -> dict[str, Any]:
    result = dict(settings)
    for key in ("venvPath", "typeshedPath", "stubPath"):
        value = result.get(key)
        if (
            isinstance(value, str)
            and value
            and not Path(value).is_absolute()
        ):
            result[key] = str((base / value).resolve())
    extra = result.get("extraPaths")
    if isinstance(extra, list):
        resolved: list[Any] = []
        for entry in extra:
            if (
                isinstance(entry, str)
                and entry
                and not Path(entry).is_absolute()
            ):
                resolved.append(str((base / entry).resolve()))
            else:
                resolved.append(entry)
        result["extraPaths"] = resolved
    environments = result.get("executionEnvironments")
    if isinstance(environments, list):
        new_environments: list[Any] = []
        for environment in environments:
            if not isinstance(environment, dict):
                new_environments.append(environment)
                continue
            environment_copy: dict[str, Any] = dict(environment)
            root = environment_copy.get("root")
            if (
                isinstance(root, str)
                and root
                and not Path(root).is_absolute()
            ):
                environment_copy["root"] = str(
                    (base / root).resolve()
                )
            environment_extra = environment_copy.get("extraPaths")
            if isinstance(environment_extra, list):
                environment_copy["extraPaths"] = [
                    (
                        str((base / item).resolve())
                        if isinstance(item, str)
                        and item
                        and not Path(item).is_absolute()
                        else item
                    )
                    for item in environment_extra
                ]
            new_environments.append(environment_copy)
        result["executionEnvironments"] = new_environments
    return result


def _load_pyright_json(
    path: Path, visited: set[Path]
) -> dict[str, Any]:
    resolved = path.resolve()
    if resolved in visited:
        return {}
    visited.add(resolved)
    with path.open(encoding="utf-8") as file:
        raw: Any = json.load(file)
    if not isinstance(raw, dict):
        return {}
    data: dict[str, Any] = dict(raw)
    extends_value = data.pop("extends", None)
    if isinstance(extends_value, str):
        extends_list = [extends_value]
    elif isinstance(extends_value, list):
        extends_list = [
            item for item in extends_value if isinstance(item, str)
        ]
    else:
        extends_list = []
    base_merged: dict[str, Any] = {}
    for item in extends_list:
        base_path = Path(item)
        if not base_path.is_absolute():
            base_path = path.parent / base_path
        if not base_path.is_file():
            continue
        try:
            loaded = _load_pyright_json(base_path, visited)
        except (OSError, json.JSONDecodeError):
            continue
        base_merged = _merge_pyright_dicts(base_merged, loaded)
    child_absolute = _absolutize_pyright_paths(data, path.parent)
    return _merge_pyright_dicts(base_merged, child_absolute)


def _load_pyright_settings(
    cwd: Path, checker: CheckerName
) -> tuple[dict[str, Any], Path]:
    for directory in (cwd, *cwd.parents):
        config_json = directory / "pyrightconfig.json"
        if config_json.is_file():
            try:
                data = _load_pyright_json(config_json, set())
            except (OSError, json.JSONDecodeError):
                data = {}
            return data, directory
        pyproject = directory / "pyproject.toml"
        if pyproject.is_file():
            data = _load_toml(pyproject)
            tool = data.get("tool")
            if isinstance(tool, dict):
                section: Any = None
                if checker == "basedpyright":
                    section = tool.get("basedpyright")
                    if section is None:
                        section = tool.get("pyright")
                else:
                    section = tool.get("pyright")
                    if section is None:
                        section = tool.get("basedpyright")
                if isinstance(section, dict):
                    return (
                        _absolutize_pyright_paths(
                            dict(section), directory
                        ),
                        directory,
                    )
    return {}, cwd


def _build_pyright_config(
    sources: list[VirtualSource], cwd: Path, checker: CheckerName
) -> dict[str, Any]:
    settings, config_dir = _load_pyright_settings(cwd, checker)
    config: dict[str, Any] = dict(settings)
    for key in (
        "extends",
        "include",
        "exclude",
        "ignore",
        "files",
    ):
        config.pop(key, None)
    extra_paths: list[str] = []
    existing = config.get("extraPaths")
    if isinstance(existing, list):
        for entry in existing:
            if isinstance(entry, str):
                extra_paths.append(entry)
    search_paths: list[Path] = [
        cwd.resolve(),
        config_dir.resolve(),
    ]
    for source in sources:
        search_paths.append(source.path.resolve().parent)
    for path in search_paths:
        text = str(path)
        if text not in extra_paths:
            extra_paths.append(text)
    config["extraPaths"] = extra_paths
    return config


def _run_pyright(
    sources: list[VirtualSource],
    checker: CheckerName,
    cwd: Path,
) -> list[Diagnostic]:
    executable_name = (
        "pyright" if checker == "pyright" else "basedpyright"
    )
    executable = shutil.which(executable_name)
    if executable is None:
        install_hint = (
            "npm install -g pyright"
            if checker == "pyright"
            else "uv tool install basedpyright"
        )
        raise CheckerUnavailable(
            f"{executable_name} is not installed. Install it with "
            f"`{install_hint}` or use --checker mypy."
        )
    diagnostics: list[Diagnostic] = []
    with tempfile.TemporaryDirectory(
        prefix="pvue-check-"
    ) as tmp_dir:
        tmp_path = Path(tmp_dir)
        virtual_map: dict[Path, VirtualSource] = {}
        virtual_files: list[str] = []
        for index, source in enumerate(sources):
            digest = hashlib.sha1(
                str(source.path.resolve()).encode("utf-8")
            ).hexdigest()[:12]
            virtual_path = (
                tmp_path / f"pvue_check_{index}_{digest}.py"
            )
            virtual_path.write_text(source.code, encoding="utf-8")
            virtual_map[virtual_path.resolve()] = source
            virtual_files.append(str(virtual_path))
        config = _build_pyright_config(sources, cwd, checker)
        config_path = tmp_path / "pyrightconfig.json"
        config_path.write_text(
            json.dumps(config, indent=2), encoding="utf-8"
        )
        command_args = [
            executable,
            "--outputjson",
            "--pythonpath",
            sys.executable,
            "--project",
            str(config_path),
            *virtual_files,
        ]
        completed = subprocess.run(
            command_args,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        output = completed.stdout.strip()
        if not output:
            if completed.returncode not in (0, 1):
                raise CheckError(
                    f"{executable_name} failed:\n"
                    f"{(completed.stdout + completed.stderr).strip()}"
                )
            return diagnostics
        try:
            payload: Any = json.loads(output)
        except json.JSONDecodeError as exc:
            raise CheckError(
                f"{executable_name} returned invalid JSON:\n"
                f"{completed.stdout}\n{completed.stderr}".strip()
            ) from exc
        raw_diagnostics: Any = (
            payload.get("generalDiagnostics", [])
            if isinstance(payload, dict)
            else []
        )
        if not isinstance(raw_diagnostics, list):
            raw_diagnostics = []
        for item in raw_diagnostics:
            if not isinstance(item, dict):
                continue
            file_value = item.get("file")
            if not isinstance(file_value, str):
                continue
            matched_source = virtual_map.get(
                Path(file_value).resolve()
            )
            if matched_source is None:
                continue
            raw_range = item.get("range")
            start: Any = (
                raw_range.get("start")
                if isinstance(raw_range, dict)
                else None
            )
            line_value: Any = (
                start.get("line")
                if isinstance(start, dict)
                else None
            )
            char_value: Any = (
                start.get("character")
                if isinstance(start, dict)
                else None
            )
            gen_line = (
                int(line_value) + 1
                if isinstance(line_value, (int, float))
                else 1
            )
            gen_col = (
                int(char_value)
                if isinstance(char_value, (int, float))
                else 0
            )
            src_line, src_col = matched_source.map_position(
                gen_line, max(gen_col, 0)
            )
            raw_severity = item.get("severity")
            if raw_severity == "error":
                severity: Severity = "error"
            elif raw_severity == "warning":
                severity = "warning"
            else:
                severity = "note"
            message = str(item.get("message", ""))
            rule_value = item.get("rule")
            rule = (
                rule_value if isinstance(rule_value, str) else None
            )
            diagnostics.append(
                Diagnostic(
                    path=matched_source.path,
                    line=src_line,
                    column=src_col + 1,
                    severity=severity,
                    message=message,
                    code=rule,
                )
            )
    return diagnostics


@dataclass
class CheckOutcome:
    diagnostics: list[Diagnostic]
    checked_files: int
    checker: str | None


def check_paths(
    paths: Sequence[Path] | None = None,
    *,
    checker: str = "auto",
    cwd: Path | None = None,
) -> CheckOutcome:
    base = (cwd if cwd is not None else Path.cwd()).resolve()
    requested = paths if paths else [Path(".")]
    files = _collect_pvue_files(requested, base)
    sources, diagnostics = _prepare_virtual_sources(files)
    selected: CheckerName | None = None
    if sources:
        selected = resolve_checker(checker, base)
        if selected == "mypy":
            diagnostics.extend(_run_mypy(sources, base))
        else:
            diagnostics.extend(_run_pyright(sources, selected, base))
    diagnostics.sort(
        key=lambda item: (
            str(item.path),
            item.line,
            item.column,
            _SEVERITY_ORDER[item.severity],
            item.message,
        )
    )
    return CheckOutcome(
        diagnostics=diagnostics,
        checked_files=len(sources),
        checker=selected,
    )
