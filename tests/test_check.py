from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from Vue.cli import main
from Vue.sfc import check as check_module
from Vue.sfc.blocks import parse_sfc
from Vue.sfc.check import (
    CheckError,
    CheckerUnavailable,
    Diagnostic,
    VirtualSource,
    check_paths,
    generate_virtual_source,
    resolve_checker,
)


def _write(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    return path


def _errors(diagnostics: list[Diagnostic]) -> list[Diagnostic]:
    return [
        diagnostic
        for diagnostic in diagnostics
        if diagnostic.severity == "error"
    ]


def _generated_position(
    code: str, needle: str
) -> tuple[int, int]:
    index = code.index(needle)
    line = code.count("\n", 0, index)
    last_newline = code.rfind("\n", 0, index)
    character = index - (last_newline + 1)
    return line, character


def test_parse_sfc_tracks_block_line_and_column() -> None:
    source = (
        "\n"
        "<script setup>\n"
        "\n"
        "count = 1\n"
        "</script>\n"
        "\n"
        "<template>\n"
        "  <label>{{ count }}</label>\n"
        "</template>\n"
    )
    sfc = parse_sfc(source)
    assert sfc.script == "count = 1"
    assert (sfc.script_line, sfc.script_col) == (4, 0)
    assert (sfc.template_line, sfc.template_col) == (
        7,
        len("<template>"),
    )

    inline = parse_sfc(
        "<script setup>count = 1</script>\n"
        "<template><label>x</label></template>\n"
    )
    assert (inline.script_line, inline.script_col) == (
        1,
        len("<script setup>"),
    )
    assert (inline.template_line, inline.template_col) == (
        2,
        len("<template>"),
    )


def test_check_reports_mapped_script_and_template_errors(
    tmp_path: Path,
) -> None:
    path = _write(
        tmp_path / "coverage.pvue",
        """<script setup>
from dataclasses import dataclass, field
from Vue import reactive

@dataclass
class Item:
    id: int
    name: str

@dataclass
class State:
    count: int = 0
    draft: str = ""
    items: list[Item] = field(default_factory=list)
    lookup: dict[str, int] = field(default_factory=dict)

state = reactive(State())
bad: int = "wrong"
</script>

<template>
  <vbox>
    <label>{{ state.count + state.draft }}</label>
    <label v-for="(item, index) in state.items" :key="item.id">{{ index + item.id }} {{ item.missing }}</label>
    <label v-for="(value, key) in state.lookup">{{ value + 1 }} {{ key.upper() }} {{ value.upper() }}</label>
    <label :class="'x' if state.count else missing_prop">x</label>
    <lineedit v-model="state.count" />
    <button @click="state.count += state.draft">bad</button>
    <label class="item-{{ state.count + state.draft }}">x</label>
  </vbox>
</template>
""",
    )
    outcome = check_paths([path], checker="mypy", cwd=tmp_path)
    errors = _errors(outcome.diagnostics)
    assert [
        (item.line, item.column, item.code) for item in errors
    ] == [
        (18, 12, "assignment"),
        (23, 29, "operator"),
        (24, 89, "attr-defined"),
        (25, 86, "attr-defined"),
        (26, 44, "name-defined"),
        (27, 24, "assignment"),
        (28, 36, "operator"),
        (29, 41, "operator"),
    ]
    assert all(item.path == path for item in errors)
    assert outcome.checked_files == 1
    assert outcome.checker == "mypy"


def test_check_accepts_typed_components(tmp_path: Path) -> None:
    path = _write(
        tmp_path / "valid.pvue",
        """<script setup>
from dataclasses import dataclass, field
from Vue import computed, reactive

@dataclass
class Item:
    id: int
    label: str

@dataclass
class State:
    count: int = 0
    draft: str = ""
    items: list[Item] = field(default_factory=list)
    lookup: dict[str, int] = field(default_factory=dict)
    show: bool = True

state = reactive(State())
double = computed(lambda: state.count * 2)

def add() -> None:
    state.count += 1

def remove(item_id: int) -> None:
    state.items[:] = [item for item in state.items if item.id != item_id]

def handle_event(event: object) -> None:
    _ = event
</script>

<template>
  <vbox>
    <label v-if="state.show">{{ double.value }}</label>
    <label v-else-if="state.count > 0">positive</label>
    <label v-else>fallback</label>
    <label v-for="(item, index) in state.items" :key="item.id">{{ index }}: {{ item.label }}</label>
    <label v-for="item in state.items">static</label>
    <label v-for="(value, key) in state.lookup">{{ key.upper() }}={{ value + 1 }}</label>
    <label v-for="(value, key, index) in state.lookup">{{ index }}:{{ key }}={{ value }}</label>
    <label class="tag-{{ state.count }}">tag</label>
    <lineedit v-model="state.draft" />
    <checkbox v-model="state.show">show</checkbox>
    <spinbox v-model="state.count" />
    <button @click="add">add</button>
    <button v-for="item in state.items" @click="remove(item.id)">x</button>
    <button @click="lambda: handle_event(event)">evt</button>
  </vbox>
</template>
""",
    )
    outcome = check_paths([path], checker="mypy", cwd=tmp_path)
    assert _errors(outcome.diagnostics) == []


def test_example_todo_app_type_checks() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    example = repo_root / "examples" / "todo_app.pvue"
    outcome = check_paths([example], checker="mypy", cwd=repo_root)
    assert _errors(outcome.diagnostics) == []


def test_check_template_syntax_error_maps_to_source_line(
    tmp_path: Path,
) -> None:
    path = _write(
        tmp_path / "syntax.pvue",
        """<script setup>
x = 1
</script>

<template>
  <vbox>
    <label>{{ 1 + }}</label>
  </vbox>
</template>
""",
    )
    outcome = check_paths([path], checker="mypy", cwd=tmp_path)
    errors = _errors(outcome.diagnostics)
    assert len(errors) == 1
    assert errors[0].line == 7
    assert errors[0].column == 1
    assert "Invalid interpolation" in errors[0].message
    assert outcome.checked_files == 0
    assert outcome.checker is None


def test_check_missing_template_reports_file_error(
    tmp_path: Path,
) -> None:
    path = _write(tmp_path / "broken.pvue", "<script>x = 1</script>\n")
    outcome = check_paths([path], checker="mypy", cwd=tmp_path)
    errors = _errors(outcome.diagnostics)
    assert len(errors) == 1
    assert (errors[0].line, errors[0].column) == (1, 1)
    assert "Missing <template> block" in errors[0].message


def test_check_maps_inline_block_columns(tmp_path: Path) -> None:
    script_path = _write(
        tmp_path / "inline-script.pvue",
        '<script setup>x: int = "bad"</script>\n'
        "<template><label>x</label></template>\n",
    )
    script_outcome = check_paths(
        [script_path], checker="mypy", cwd=tmp_path
    )
    script_errors = _errors(script_outcome.diagnostics)
    assert [
        (item.line, item.column, item.code)
        for item in script_errors
    ] == [(1, 24, "assignment")]

    template_path = _write(
        tmp_path / "inline-template.pvue",
        "<script setup>\ncount = 1\n</script>\n"
        "<template><label>{{ missing }}</label></template>\n",
    )
    template_outcome = check_paths(
        [template_path], checker="mypy", cwd=tmp_path
    )
    template_errors = _errors(template_outcome.diagnostics)
    assert [
        (item.line, item.column, item.code)
        for item in template_errors
    ] == [(4, 21, "name-defined")]


def test_check_maps_multiline_interpolation_error(
    tmp_path: Path,
) -> None:
    path = _write(
        tmp_path / "multiline.pvue",
        """<script setup>
from dataclasses import dataclass
from Vue import reactive

@dataclass
class State:
    count: int = 0
    draft: str = ""

state = reactive(State())
</script>

<template>
  <label>{{
    state.count
    + state.draft
  }}</label>
</template>
""",
    )
    outcome = check_paths([path], checker="mypy", cwd=tmp_path)
    errors = _errors(outcome.diagnostics)
    assert [
        (item.line, item.column, item.code) for item in errors
    ] == [(16, 7, "operator")]


def test_check_without_script_checks_template_expressions(
    tmp_path: Path,
) -> None:
    path = _write(
        tmp_path / "template-only.pvue",
        "<template>\n"
        '  <label>{{ missing_name }}</label>\n'
        "</template>\n",
    )
    outcome = check_paths([path], checker="mypy", cwd=tmp_path)
    errors = _errors(outcome.diagnostics)
    assert [
        (item.line, item.column, item.code) for item in errors
    ] == [(2, 13, "name-defined")]


def test_cli_prints_diagnostics_and_sets_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    monkeypatch.chdir(tmp_path)
    bad = _write(
        tmp_path / "bad.pvue",
        "<script setup>\n"
        'x: int = "bad"\n'
        "</script>\n"
        "<template><label>x</label></template>\n",
    )
    assert main(["check", str(bad), "--checker", "mypy"]) == 1
    captured = capsys.readouterr()
    assert "bad.pvue:2:10: error:" in captured.out
    assert "Found 1 error(s) in 1 file(s)" in captured.out

    good = _write(
        tmp_path / "good.pvue",
        "<script setup>\n"
        "x: int = 1\n"
        "</script>\n"
        "<template><label>x</label></template>\n",
    )
    assert main(["check", str(good), "--checker", "mypy"]) == 0
    captured = capsys.readouterr()
    assert "Success: no issues found in 1 file(s)" in captured.out
    assert "checked with mypy" in captured.out


def test_cli_reports_missing_paths_and_empty_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    monkeypatch.chdir(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["check", str(empty)]) == 0
    assert "No .pvue files found" in capsys.readouterr().out

    assert main(["check", "missing.pvue"]) == 2
    captured = capsys.readouterr()
    assert "Path does not exist" in captured.err

    notes = _write(tmp_path / "notes.txt", "hello")
    assert main(["check", str(notes)]) == 2
    assert "Not a .pvue file" in capsys.readouterr().err


def test_check_checks_multiple_files_independently(
    tmp_path: Path,
) -> None:
    first = _write(
        tmp_path / "first.pvue",
        "<script setup>\n"
        'first: int = "bad"\n'
        "</script>\n"
        "<template><label>first</label></template>\n",
    )
    second_dir = tmp_path / "nested"
    second_dir.mkdir()
    second = _write(
        second_dir / "second.pvue",
        "<script setup>\n"
        'second: int = "bad"\n'
        "</script>\n"
        "<template><label>second</label></template>\n",
    )
    outcome = check_paths(
        [tmp_path], checker="mypy", cwd=tmp_path
    )
    errors = _errors(outcome.diagnostics)
    assert {
        (item.path.resolve(), item.line, item.code)
        for item in errors
    } == {
        (first.resolve(), 2, "assignment"),
        (second.resolve(), 2, "assignment"),
    }
    assert outcome.checked_files == 2


def test_basedpyright_adapter_uses_basedpyright_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_path = _write(
        tmp_path / "app.pvue",
        "<template><label>x</label></template>\n",
    )
    virtual = generate_virtual_source(
        parse_sfc(
            source_path.read_text(encoding="utf-8"),
            path=source_path,
        ),
        source_path,
    )
    _write(
        tmp_path / "pyproject.toml",
        "[tool.basedpyright]\n"
        'typeCheckingMode = "strict"\n',
    )
    captured: dict[str, Any] = {}

    def fake_run(
        args: list[str], **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        captured["args"] = args
        project_index = args.index("--project")
        config_path = Path(args[project_index + 1])
        captured["config"] = json.loads(
            config_path.read_text(encoding="utf-8")
        )
        return subprocess.CompletedProcess(
            args,
            0,
            json.dumps({"generalDiagnostics": []}),
            "",
        )

    monkeypatch.setattr(
        check_module.shutil,
        "which",
        lambda name: (
            "/fake/basedpyright"
            if name == "basedpyright"
            else None
        ),
    )
    monkeypatch.setattr(check_module.subprocess, "run", fake_run)

    diagnostics = check_module._run_pyright(
        [virtual], "basedpyright", tmp_path
    )
    assert diagnostics == []
    assert captured["args"][0] == "/fake/basedpyright"
    assert captured["config"]["typeCheckingMode"] == "strict"
    assert str(tmp_path.resolve()) in captured["config"]["extraPaths"]


def test_check_discovers_pvue_files_and_skips_generated_dirs(
    tmp_path: Path,
) -> None:
    invalid = "<template><label>{{ 1 + }}</label></template>\n"
    first = _write(tmp_path / "a.pvue", invalid)
    nested_dir = tmp_path / "nested"
    nested_dir.mkdir()
    second = _write(nested_dir / "b.pvue", invalid)
    hidden_dir = tmp_path / ".hidden"
    hidden_dir.mkdir()
    _write(hidden_dir / "c.pvue", invalid)
    node_modules = tmp_path / "node_modules"
    node_modules.mkdir()
    _write(node_modules / "d.pvue", invalid)

    outcome = check_paths([tmp_path, first], checker="mypy", cwd=tmp_path)
    reported = {diagnostic.path.resolve() for diagnostic in outcome.diagnostics}
    assert reported == {first.resolve(), second.resolve()}


def test_resolve_checker_detects_project_configuration(
    tmp_path: Path,
) -> None:
    cases = [
        ("pyproject.toml", '[tool.pyright]\ntypeCheckingMode = "strict"\n', "pyright"),
        ("pyproject.toml", "[tool.basedpyright]\n", "basedpyright"),
        ("pyproject.toml", "[tool.mypy]\nstrict = true\n", "mypy"),
        ("pyrightconfig.json", "{}", "pyright"),
        ("mypy.ini", "[mypy]\n", "mypy"),
    ]
    for index, (filename, content, expected) in enumerate(cases):
        project = tmp_path / f"project-{index}"
        project.mkdir()
        _write(project / filename, content)
        assert resolve_checker("auto", project) == expected

    both = tmp_path / "both"
    both.mkdir()
    _write(both / "pyproject.toml", "[tool.mypy]\n")
    _write(both / "pyrightconfig.json", "{}")
    assert resolve_checker("auto", both) == "pyright"
    assert resolve_checker("mypy", both) == "mypy"
    with pytest.raises(CheckError, match="Unknown checker"):
        resolve_checker("ruff", both)


def test_checker_unavailable_reports_actionable_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(
        tmp_path / "app.pvue",
        "<template><label>{{ missing }}</label></template>\n",
    )
    monkeypatch.setattr(check_module, "_mypy_command", lambda: None)
    with pytest.raises(CheckerUnavailable, match="mypy"):
        check_paths([path], checker="mypy", cwd=tmp_path)

    monkeypatch.setattr(check_module.shutil, "which", lambda _name: None)
    with pytest.raises(CheckerUnavailable, match="pyright"):
        check_paths([path], checker="pyright", cwd=tmp_path)


def test_pyright_adapter_maps_diagnostics_and_merges_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source_path = _write(
        tmp_path / "app.pvue",
        "<script setup>\n"
        "from Vue import reactive\n"
        "\n"
        'state = reactive({"count": 1})\n'
        "</script>\n"
        "\n"
        "<template>\n"
        '  <label>{{ state["count"] }}</label>\n'
        "  <label>{{ missing }}</label>\n"
        "</template>\n",
    )
    text = source_path.read_text(encoding="utf-8")
    virtual = generate_virtual_source(
        parse_sfc(text, path=source_path), source_path
    )

    configs_dir = tmp_path / "configs"
    configs_dir.mkdir()
    (tmp_path / "lib").mkdir()
    _write(
        configs_dir / "base.json",
        json.dumps(
            {
                "typeCheckingMode": "strict",
                "extraPaths": ["../lib"],
            }
        ),
    )
    _write(
        tmp_path / "pyrightconfig.json",
        json.dumps(
            {
                "extends": "configs/base.json",
                "reportMissingImports": "error",
            }
        ),
    )

    captured: dict[str, Any] = {}

    def fake_run(
        args: list[str], **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        captured["args"] = args
        project_index = args.index("--project")
        config_path = Path(args[project_index + 1])
        captured["config"] = json.loads(
            config_path.read_text(encoding="utf-8")
        )
        virtual_file = Path(args[-1])
        generated = virtual_file.read_text(encoding="utf-8")
        count_line, count_char = _generated_position(
            generated, 'state["count"]'
        )
        missing_line, missing_char = _generated_position(
            generated, "missing"
        )
        payload = {
            "generalDiagnostics": [
                {
                    "file": str(virtual_file),
                    "severity": "error",
                    "message": "missing is not defined",
                    "rule": "reportUndefinedVariable",
                    "range": {
                        "start": {
                            "line": missing_line,
                            "character": missing_char,
                        }
                    },
                },
                {
                    "file": str(virtual_file),
                    "severity": "warning",
                    "message": "unused value",
                    "rule": "reportUnusedExpression",
                    "range": {
                        "start": {
                            "line": count_line,
                            "character": count_char,
                        }
                    },
                },
                {
                    "file": "/tmp/other_module.py",
                    "severity": "error",
                    "message": "foreign file",
                    "rule": "reportGeneralTypeIssues",
                    "range": {
                        "start": {"line": 0, "character": 0}
                    },
                },
            ]
        }
        return subprocess.CompletedProcess(
            args, 0, json.dumps(payload), ""
        )

    monkeypatch.setattr(
        check_module.shutil,
        "which",
        lambda name: "/fake/pyright" if name == "pyright" else None,
    )
    monkeypatch.setattr(check_module.subprocess, "run", fake_run)

    diagnostics = check_module._run_pyright(
        [virtual], "pyright", tmp_path
    )
    assert captured["args"][0] == "/fake/pyright"
    assert "--outputjson" in captured["args"]
    config = captured["config"]
    assert config["typeCheckingMode"] == "strict"
    assert config["reportMissingImports"] == "error"
    assert str((tmp_path / "lib").resolve()) in config["extraPaths"]
    assert str(tmp_path.resolve()) in config["extraPaths"]

    source_lines = text.split("\n")
    expected_count_column = (
        source_lines[7].index('state["count"]') + 1
    )
    expected_missing_column = source_lines[8].index("missing") + 1
    assert [
        (
            item.path,
            item.line,
            item.column,
            item.severity,
            item.code,
        )
        for item in diagnostics
    ] == [
        (
            source_path,
            9,
            expected_missing_column,
            "error",
            "reportUndefinedVariable",
        ),
        (
            source_path,
            8,
            expected_count_column,
            "warning",
            "reportUnusedExpression",
        ),
    ]
