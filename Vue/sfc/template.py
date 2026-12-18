from __future__ import annotations

import ast
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, TypeAlias, cast

from ..renderer.vnode import VNode

_INTERP_RE = re.compile(r"\{\{(.*?)\}\}", re.DOTALL)
_MISSING = object()
_ATTR_SCAN_RE = re.compile(
    r"""\s*([^\s=/>]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?"""
)
_TAG_NAME_RE = re.compile(r"<\s*[^\s/>]+")

_TAG_ALIASES: dict[str, str] = {
    "hbox": "QHBoxLayout",
    "vbox": "QVBoxLayout",
    "gridlayout": "QGridLayout",
    "frame": "QFrame",
    "widget": "QWidget",
    "label": "QLabel",
    "button": "QPushButton",
    "toolbutton": "QToolButton",
    "lineedit": "QLineEdit",
    "textedit": "QTextEdit",
    "plaintextedit": "QPlainTextEdit",
    "checkbox": "QCheckBox",
    "radiobutton": "QRadioButton",
    "progressbar": "QProgressBar",
    "slider": "QSlider",
    "spinbox": "QSpinBox",
    "combobox": "QComboBox",
    "scrollarea": "QScrollArea",
    "tabwidget": "QTabWidget",
    "splitter": "QSplitter",
}

_TEXT_PROP_TAGS = {
    "label",
    "button",
    "checkbox",
    "radiobutton",
    "toolbutton",
}

_V_MODEL_BINDINGS: dict[str, tuple[str, str]] = {
    "lineedit": ("text", "on_text_changed"),
    "checkbox": ("checked", "on_toggled"),
    "radiobutton": ("checked", "on_toggled"),
    "slider": ("value", "on_value_changed"),
    "spinbox": ("value", "on_value_changed"),
}

_EVENT_ALIASES = {
    "click": "clicked",
}

_PROP_ALIASES = {
    "placeholder": "placeholder_text",
    "tooltip": "tool_tip",
}


class TemplateSyntaxError(Exception):
    def __init__(self, message: str, line: int | None = None) -> None:
        self.message = message
        self.line = line
        text = f"{message} (line {line})" if line is not None else message
        super().__init__(text)


@dataclass
class TextNode:
    text: str
    line: int
    col: int = 0
    raw: str = ""


@dataclass
class ElementNode:
    tag: str
    attrs: list[tuple[str, str | None]]
    children: list[Node]
    line: int
    col: int = 0
    attr_positions: list[tuple[int, int]] = field(default_factory=list)


Node: TypeAlias = TextNode | ElementNode


def _offset_to_pos(
    text: str, offset: int, start_line: int, start_col: int
) -> tuple[int, int]:
    prefix = text[:offset]
    newlines = prefix.count("\n")
    if newlines == 0:
        return start_line, start_col + offset
    last_newline = prefix.rfind("\n")
    return start_line + newlines, offset - last_newline - 1


def _scan_attr_positions(
    raw_tag: str, start_line: int, start_col: int, count: int
) -> list[tuple[int, int]]:
    positions: list[tuple[int, int]] = []
    tag_match = _TAG_NAME_RE.match(raw_tag)
    pos = tag_match.end() if tag_match is not None else 1
    while len(positions) < count:
        match = _ATTR_SCAN_RE.match(raw_tag, pos)
        if match is None or match.end() == pos:
            break
        pos = match.end()
        value_offset = match.start(1)
        for group_index in (2, 3, 4):
            if match.group(group_index) is not None:
                value_offset = match.start(group_index)
                break
        positions.append(
            _offset_to_pos(raw_tag, value_offset, start_line, start_col)
        )
    if len(positions) != count:
        fallback = (start_line, start_col)
        return [fallback] * count
    return positions


class _TemplateHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = ElementNode(tag="__root__", attrs=[], children=[], line=1)
        self.stack: list[ElementNode] = [self.root]

    def _make_element(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> ElementNode:
        line, col = self.getpos()
        raw_tag = self.get_starttag_text() or ""
        return ElementNode(
            tag=tag.lower(),
            attrs=attrs,
            children=[],
            line=line,
            col=col,
            attr_positions=_scan_attr_positions(
                raw_tag, line, col, len(attrs)
            ),
        )

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        node = self._make_element(tag, attrs)
        self.stack[-1].children.append(node)
        self.stack.append(node)

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        node = self._make_element(tag, attrs)
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag: str) -> None:
        line = self.getpos()[0]
        normalized = tag.lower()
        if len(self.stack) == 1:
            raise TemplateSyntaxError(
                f"Unexpected closing tag </{normalized}>", line
            )
        current = self.stack[-1]
        if current.tag != normalized:
            raise TemplateSyntaxError(
                f"Mismatched closing tag </{normalized}>; "
                f"expected </{current.tag}>",
                line,
            )
        self.stack.pop()

    def handle_data(self, data: str) -> None:
        normalized = " ".join(data.split())
        if normalized == "":
            return
        line, col = self.getpos()
        self.stack[-1].children.append(
            TextNode(text=normalized, line=line, col=col, raw=data)
        )

    def handle_comment(self, data: str) -> None:
        return

    def close(self) -> None:
        super().close()
        if len(self.stack) > 1:
            node = self.stack[-1]
            raise TemplateSyntaxError(f"Unclosed tag <{node.tag}>", node.line)


def parse_template(template: str) -> list[Node]:
    parser = _TemplateHTMLParser()
    parser.feed(template)
    parser.close()
    return parser.root.children


def _attr_value(node: ElementNode, name: str) -> object:
    for key, value in node.attrs:
        if key == name:
            return value
    return _MISSING


def _has_attr(node: ElementNode, name: str) -> bool:
    return _attr_value(node, name) is not _MISSING


def _require_attr_value(node: ElementNode, name: str, line: int) -> str:
    value = _attr_value(node, name)
    if value is _MISSING or not isinstance(value, str) or not value.strip():
        raise TemplateSyntaxError(f"{name} requires an expression", line)
    return value.strip()


def _strip_attrs(node: ElementNode, names: set[str]) -> ElementNode:
    attrs: list[tuple[str, str | None]] = []
    positions: list[tuple[int, int]] = []
    for index, (key, value) in enumerate(node.attrs):
        if key in names:
            continue
        attrs.append((key, value))
        if index < len(node.attr_positions):
            positions.append(node.attr_positions[index])
    return ElementNode(
        tag=node.tag,
        attrs=attrs,
        children=node.children,
        line=node.line,
        col=node.col,
        attr_positions=positions,
    )


def _validate_expr(expr: str, line: int, context: str) -> None:
    try:
        ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise TemplateSyntaxError(
            f"Invalid {context} {expr!r}: {exc.msg}", line
        ) from exc


def _validate_assignment_target(target: str, line: int) -> None:
    if not target:
        raise TemplateSyntaxError("v-model requires a target expression", line)
    try:
        ast.parse(f"{target} = None", mode="exec")
    except SyntaxError as exc:
        raise TemplateSyntaxError(
            f"Invalid v-model target {target!r}: {exc.msg}", line
        ) from exc


def _classify_event_expr(expr: str, line: int) -> bool:
    try:
        ast.parse(expr, mode="eval")
        return True
    except SyntaxError:
        pass
    try:
        ast.parse(expr, mode="exec")
        return False
    except SyntaxError as exc:
        raise TemplateSyntaxError(
            f"Invalid event expression {expr!r}: {exc.msg}", line
        ) from exc


def _parse_v_for(
    value: str, line: int
) -> tuple[str, str, list[str], int]:
    try:
        module = ast.parse(f"for {value}:\n    pass\n", mode="exec")
    except SyntaxError as exc:
        raise TemplateSyntaxError(
            f"Invalid v-for expression {value!r}: {exc.msg}", line
        ) from exc
    if not module.body or not isinstance(module.body[0], ast.For):
        raise TemplateSyntaxError(f"Invalid v-for expression {value!r}", line)
    for_node = module.body[0]
    names: list[str] = []
    for child in ast.walk(for_node.target):
        if isinstance(child, ast.Name):
            names.append(child.id)
    if not names:
        raise TemplateSyntaxError(
            f"v-for target {ast.unparse(for_node.target)!r} has no variables",
            line,
        )
    target = for_node.target
    if isinstance(target, ast.Name):
        arity = 1
    elif isinstance(target, (ast.Tuple, ast.List)):
        arity = len(target.elts)
        if arity < 1 or arity > 3:
            raise TemplateSyntaxError(
                "v-for supports 1 to 3 loop variables", line
            )
    else:
        raise TemplateSyntaxError(
            f"Invalid v-for target {ast.unparse(target)!r}", line
        )
    return (
        ast.unparse(target),
        ast.unparse(for_node.iter),
        names,
        arity,
    )


def _compile_text_expr(text: str, line: int) -> str:
    pieces: list[str] = []
    position = 0
    for match in _INTERP_RE.finditer(text):
        literal = text[position : match.start()]
        if literal:
            pieces.append(repr(literal))
        expr = match.group(1).strip()
        if not expr:
            raise TemplateSyntaxError("Empty interpolation", line)
        _validate_expr(expr, line, "interpolation")
        pieces.append(f"str({expr})")
        position = match.end()
    tail = text[position:]
    if tail:
        pieces.append(repr(tail))
    if not pieces:
        return "''"
    return " + ".join(pieces)


def _coerce_static(value: str | None) -> Any:
    if value is None:
        return True
    stripped = value.strip()
    if stripped == "":
        return ""
    lowered = stripped.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if lowered in ("none", "null"):
        return None
    try:
        return ast.literal_eval(stripped)
    except (ValueError, SyntaxError):
        return value


def _normalize_attr_name(name: str) -> str:
    return name.replace("-", "_")


def _normalize_prop_name(name: str) -> str:
    normalized = _normalize_attr_name(name)
    return _PROP_ALIASES.get(normalized, normalized)


class CompiledTemplate:
    def __init__(self, source: str, filename: str = "<template>") -> None:
        self.source = source
        self.filename = filename
        try:
            self._code = compile(source, filename, "exec")
        except SyntaxError as exc:
            raise TemplateSyntaxError(
                f"Failed to compile template: {exc.msg}", exc.lineno
            ) from exc

    def bind(
        self, namespace: dict[str, Any]
    ) -> Callable[[], VNode | None]:
        exec(self._code, namespace)
        render = namespace.get("__pvue_render__")
        if not callable(render):
            raise RuntimeError(
                "Compiled template did not define __pvue_render__"
            )
        return cast(Callable[[], VNode | None], render)


class TemplateCompiler:
    def __init__(self, template: str) -> None:
        self.template = template
        self._lines: list[str] = []
        self._indent = 0
        self._counter = 0
        self._loop_vars: list[list[str]] = []

    def compile(self) -> CompiledTemplate:
        root_children = parse_template(self.template)
        self._lines = [
            "from Vue.renderer import (",
            "    VElement as __pvue_VElement,",
            "    VFragment as __pvue_VFragment,",
            "    VText as __pvue_VText,",
            ")",
            "from Vue.sfc.runtime import (",
            "    invoke_event as __pvue_invoke_event,",
            "    iterate_v_for as __pvue_iterate,",
            ")",
            "",
            "def __pvue_render__():",
        ]
        self._indent = 1
        root_var = self._new("children")
        self._emit(f"{root_var} = []")
        self._compile_nodes(root_children, root_var)
        self._emit(
            f"return {root_var}[0] if len({root_var}) == 1 "
            f"else __pvue_VFragment(*{root_var})"
        )
        source = "\n".join(self._lines) + "\n"
        return CompiledTemplate(source)

    def _new(self, kind: str) -> str:
        self._counter += 1
        return f"__pvue_{kind}_{self._counter}"

    def _emit(self, line: str) -> None:
        self._lines.append("    " * self._indent + line)

    def _active_loop_vars(self) -> list[str]:
        result: list[str] = []
        for names in self._loop_vars:
            for name in names:
                if name not in result:
                    result.append(name)
        return result

    def _compile_nodes(
        self, nodes: list[Node], target_var: str
    ) -> None:
        index = 0
        while index < len(nodes):
            node = nodes[index]
            if isinstance(node, TextNode):
                text_expr = _compile_text_expr(node.text, node.line)
                self._emit(
                    f"{target_var}.append(__pvue_VText({text_expr}))"
                )
                index += 1
                continue

            if _has_attr(node, "v-else-if") or _has_attr(node, "v-else"):
                raise TemplateSyntaxError(
                    "v-else-if/v-else must follow a v-if element",
                    node.line,
                )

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
                self._compile_if_chain(chain, target_var)
                continue

            self._compile_node_body(node, target_var)
            index += 1

    def _compile_if_chain(
        self,
        chain: list[tuple[ElementNode, str | None]],
        target_var: str,
    ) -> None:
        for branch_index, (node, condition) in enumerate(chain):
            stripped = _strip_attrs(
                node, {"v-if", "v-else-if", "v-else"}
            )
            if condition is None:
                self._emit("else:")
            else:
                context = "v-if" if branch_index == 0 else "v-else-if"
                _validate_expr(condition, node.line, context)
                keyword = "if" if branch_index == 0 else "elif"
                self._emit(f"{keyword} {condition}:")
            self._indent += 1
            self._compile_node_body(stripped, target_var)
            self._indent -= 1

    def _compile_node_body(
        self, node: ElementNode, target_var: str
    ) -> None:
        if _has_attr(node, "v-for"):
            value = _require_attr_value(node, "v-for", node.line)
            target_src, iter_src, names, arity = _parse_v_for(
                value, node.line
            )
            self._emit(
                f"for {target_src} in __pvue_iterate({iter_src}, {arity}):"
            )
            self._indent += 1
            self._loop_vars.append(names)
            try:
                stripped = _strip_attrs(node, {"v-for"})
                self._compile_element(stripped, target_var)
            finally:
                self._loop_vars.pop()
                self._indent -= 1
            return
        self._compile_element(node, target_var)

    def _compile_element(
        self, node: ElementNode, target_var: str
    ) -> None:
        props: list[tuple[str, str]] = []
        event_handlers: list[tuple[str, str, str]] = []
        key_expr: str | None = None
        v_model_target: str | None = None

        for name, raw_value in node.attrs:
            lower_name = name.lower()
            if lower_name in ("v-if", "v-else-if", "v-else", "v-for"):
                continue

            if lower_name == "v-model":
                if v_model_target is not None:
                    raise TemplateSyntaxError(
                        "Multiple v-model directives on one element",
                        node.line,
                    )
                v_model_target = _require_attr_value(
                    node, "v-model", node.line
                )
                continue

            if lower_name.startswith("v-bind:") or lower_name.startswith(":"):
                prop_name = (
                    lower_name[5:]
                    if lower_name.startswith("v-bind:")
                    else lower_name[1:]
                )
                expr = (raw_value or "").strip()
                if not expr:
                    raise TemplateSyntaxError(
                        f"v-bind:{prop_name} requires an expression",
                        node.line,
                    )
                _validate_expr(expr, node.line, f"v-bind:{prop_name}")
                normalized = _normalize_prop_name(prop_name)
                if normalized == "key":
                    key_expr = expr
                elif normalized == "class":
                    props.append(("object_name", expr))
                elif normalized == "style":
                    props.append(("style_sheet", expr))
                else:
                    props.append((normalized, expr))
                continue

            if lower_name.startswith("v-on:") or lower_name.startswith("@"):
                event_name = (
                    lower_name[5:]
                    if lower_name.startswith("v-on:")
                    else lower_name[1:]
                )
                expr = (raw_value or "").strip()
                if not expr:
                    raise TemplateSyntaxError(
                        f"Event handler @{event_name} requires an expression",
                        node.line,
                    )
                signal_name = _EVENT_ALIASES.get(
                    event_name, event_name
                )
                prop_key = "on_" + _normalize_attr_name(signal_name)
                event_handlers.append((prop_key, "event", expr))
                continue

            if lower_name.startswith("v-"):
                raise TemplateSyntaxError(
                    f"Unsupported directive {name!r}", node.line
                )

            if lower_name == "key":
                key_expr = repr(_coerce_static(raw_value))
            elif lower_name == "class":
                if raw_value is not None and "{{" in raw_value:
                    props.append(
                        (
                            "object_name",
                            _compile_text_expr(raw_value, node.line),
                        )
                    )
                else:
                    props.append(
                        ("object_name", repr(raw_value or ""))
                    )
            elif lower_name == "style":
                if raw_value is not None and "{{" in raw_value:
                    props.append(
                        (
                            "style_sheet",
                            _compile_text_expr(raw_value, node.line),
                        )
                    )
                else:
                    props.append(
                        ("style_sheet", repr(raw_value or ""))
                    )
            else:
                prop_key = _normalize_prop_name(lower_name)
                if raw_value is not None and "{{" in raw_value:
                    props.append(
                        (
                            prop_key,
                            _compile_text_expr(raw_value, node.line),
                        )
                    )
                else:
                    props.append(
                        (prop_key, repr(_coerce_static(raw_value)))
                    )

        if v_model_target is not None:
            binding = _V_MODEL_BINDINGS.get(node.tag)
            if binding is None:
                raise TemplateSyntaxError(
                    f"v-model is not supported on <{node.tag}>",
                    node.line,
                )
            _validate_assignment_target(v_model_target, node.line)
            model_prop, model_event = binding
            props.append((model_prop, v_model_target))
            event_handlers.append(
                (model_event, "model", v_model_target)
            )

        if node.tag == "spacer":
            qt_tag = "QWidget"
            props.append(("expand", "True"))
            if node.children:
                raise TemplateSyntaxError(
                    "<spacer> cannot have children", node.line
                )
        else:
            qt_tag = _TAG_ALIASES.get(node.tag, "")
            if not qt_tag:
                raise TemplateSyntaxError(
                    f"Unknown tag <{node.tag}>", node.line
                )

        children_nodes = node.children
        if children_nodes and all(
            isinstance(child, TextNode) for child in children_nodes
        ):
            text_parts = [
                _compile_text_expr(child.text, child.line)
                for child in cast(list[TextNode], children_nodes)
            ]
            text_expr = (
                text_parts[0]
                if len(text_parts) == 1
                else " + ".join(text_parts)
            )
            if node.tag in _TEXT_PROP_TAGS:
                if any(key == "text" for key, _ in props):
                    raise TemplateSyntaxError(
                        "Cannot set both text attribute and text children",
                        node.line,
                    )
                props.append(("text", text_expr))
                children_nodes = []

        props_var = self._new("props")
        self._emit(f"{props_var} = {{}}")
        for prop_key, prop_expr in props:
            self._emit(
                f"{props_var}[{prop_key!r}] = {prop_expr}"
            )
        for prop_key, kind, payload in event_handlers:
            if kind == "model":
                handler_name = self._emit_model_handler(
                    payload, node.line
                )
            else:
                handler_name = self._emit_event_handler(
                    payload, node.line
                )
            self._emit(
                f"{props_var}[{prop_key!r}] = {handler_name}"
            )

        key_arg = key_expr if key_expr is not None else "None"
        if children_nodes:
            children_var = self._new("children")
            self._emit(f"{children_var} = []")
            self._compile_nodes(children_nodes, children_var)
            self._emit(
                f"{target_var}.append(__pvue_VElement("
                f"{qt_tag!r}, *{children_var}, key={key_arg}, "
                f"**{props_var}))"
            )
        else:
            self._emit(
                f"{target_var}.append(__pvue_VElement("
                f"{qt_tag!r}, key={key_arg}, **{props_var}))"
            )

    def _emit_handler_header(self, name: str) -> None:
        loop_vars = self._active_loop_vars()
        defaults = "".join(
            f", {variable}={variable}" for variable in loop_vars
        )
        self._emit(f"def {name}(*__args{defaults}):")
        self._indent += 1

    def _emit_event_handler(self, expr: str, line: int) -> str:
        name = self._new("handler")
        is_expression = _classify_event_expr(expr, line)
        self._emit_handler_header(name)
        try:
            self._emit(
                "event = __args[0] if len(__args) == 1 else __args"
            )
            if is_expression:
                self._emit(f"__pvue_result = ({expr})")
                self._emit("if callable(__pvue_result):")
                self._indent += 1
                self._emit(
                    "__pvue_invoke_event(__pvue_result, __args)"
                )
                self._indent -= 1
            else:
                self._emit_statements(expr)
        finally:
            self._indent -= 1
        return name

    def _emit_model_handler(self, target: str, line: int) -> str:
        name = self._new("handler")
        self._emit_handler_header(name)
        try:
            self._emit("event = __args[0] if __args else None")
            self._emit(f"{target} = event")
        finally:
            self._indent -= 1
        return name

    def _emit_statements(self, source: str) -> None:
        raw_lines = source.splitlines()
        if not raw_lines:
            return
        first = raw_lines[0]
        base_indent = len(first) - len(first.lstrip())
        for raw_line in raw_lines:
            if not raw_line.strip():
                continue
            line = (
                raw_line[base_indent:]
                if len(raw_line) >= base_indent
                else raw_line.lstrip()
            )
            self._emit(line.rstrip())


def compile_template(template: str) -> CompiledTemplate:
    return TemplateCompiler(template).compile()
