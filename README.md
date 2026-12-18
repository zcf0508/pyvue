本项目是按照霍春阳的 [Vue.js 设计与实现](https://book.douban.com/subject/35768338/)，用 Python 实现其中的相关内容。

项目使用 [uv](https://docs.astral.sh/uv/) 管理环境和依赖，要求 Python 3.12+，GUI 渲染后端使用 PySide6。

## 环境与测试

```bash
# 安装依赖（包含 PySide6）
uv sync

# 运行测试（无头环境会自动使用 Qt 的 offscreen 平台）
uv run pytest

# 类型检查
uv run mypy Vue

# 检查 .pvue 单文件组件（默认使用 mypy，也支持 pyright / basedpyright）
uv run pvue check
```

在 CI 或没有显示器的环境中，可以显式设置：

```bash
QT_QPA_PLATFORM=offscreen uv run pytest
```

`.pvue` 的语法高亮在 `packages/pvue-vscode`（pnpm workspace），需要 Node.js 24+：

```bash
pnpm install
pnpm gen:grammar   # 用 monogram 重新生成 TextMate 语法和语言配置
pnpm test:grammar  # 对 examples/todo_app.pvue 做 token 冒烟测试
```

## 响应式系统

```python
from dataclasses import dataclass

from Vue import batch, computed, effect, reactive, readonly, ref, watch

# 容器支持 dict / list / set，也可以直接代理 dataclass 或普通对象
state = reactive({"count": 0})
double = computed(lambda: state["count"] * 2)

@effect
def render():
    print(state["count"], double.value)

state["count"] += 1  # 自动触发 effect 和 computed 更新

watch(double, lambda new, old: print(f"double: {old} -> {new}"))

# dataclass / 普通对象使用属性访问，类型信息完整保留
@dataclass
class Store:
    count: int = 0

    def increment(self) -> None:
        self.count += 1

store = reactive(Store())
store.increment()

# ref / to_ref / to_refs / proxy_refs
count = ref(1)
count.value += 1

# readonly / shallow_reactive / shallow_readonly
view = readonly(store)
```

响应式对象支持 `reactive`、`shallow_reactive`、`readonly`、`shallow_readonly`，以及 `effect`、`computed`、`watch`、`batch`、`ref`、`to_ref`、`to_refs`、`proxy_refs`、`to_raw` 等 API。

## PySide6 渲染器

```python
from PySide6.QtWidgets import QApplication, QWidget

from Vue import reactive
from Vue.renderer import PySide6Renderer, VButton, VHBoxLayout, VLabel

state = reactive({"count": 0})
window = QWidget()
renderer = PySide6Renderer()

handle = renderer.mount(
    lambda: VHBoxLayout(
        VLabel(text=f"count={state['count']}"),
        VButton(
            text="+1",
            clicked=lambda: state.__setitem__("count", state["count"] + 1),
        ),
    ),
    window,
)

window.show()
```

渲染函数中的响应式读取会被自动追踪，状态变化时只做必要的 diff 更新；列表子节点支持 `key` 复用。可用组件包括 `VWidget`、`VLabel`、`VButton`、`VLineEdit`、`VHBoxLayout`、`VVBoxLayout`、`VFragment`，也可以通过 `VElement` 使用任意 Qt Widget 类。

## `.pvue` 单文件组件

支持类似 Vue SFC 的写法：`<script setup>` 写 Python 状态和函数，`<template>` 写声明式界面，`<style>` 写 QSS。

```python
from pathlib import Path

from PySide6.QtWidgets import QApplication, QWidget

from Vue.sfc import mount_sfc

app = QApplication([])
window = QWidget()
handle = mount_sfc(Path("examples/todo_app.pvue"), window)
window.show()
app.exec()
```

模板支持 `{{ expr }}`、`v-if` / `v-else-if` / `v-else`、`v-for`（含 `(item, index)`）、`:prop`、`@event`、`v-model`、`class`（映射到 Qt `objectName`）、`<spacer />` 等；`<script setup>` 直接执行 Python，模板表达式在渲染 effect 中求值并自动追踪响应式依赖。

## `.pvue` 类型检查

`pvue check` 会把 `.pvue` 编译成虚拟 Python（`<script setup>` 加上模板表达式的检查函数），再把检查器诊断的行列精确映射回 `.pvue` 原文：

```bash
uv run pvue check                       # 默认检查当前目录下的 .pvue
uv run pvue check examples/todo_app.pvue
uv run pvue check --checker pyright     # mypy | pyright | basedpyright | auto
```

- 检查范围包括脚本类型错误，以及 `{{ }}`、`v-if` / `v-else-if`、`v-for`、`:prop`、`@event`、`v-model` 和属性插值里的表达式；`v-for` 会按列表/字典类型推断循环变量，`v-model` 会检查赋值目标类型。
- `--checker auto` 会根据项目配置自动选择：`pyrightconfig.json`、`[tool.pyright]` / `[tool.basedpyright]`、`[tool.mypy]` / `mypy.ini` 等；都没有配置时优先使用已安装的 mypy。
- mypy 通过 `--shadow-file` 直接检查虚拟源码；pyright / basedpyright 通过临时项目配置调用对应 CLI，需要先安装 `pyright` 或 `basedpyright` 命令（例如 `npm install -g pyright`）。
- VS Code 的 Pylance 本身没有 CLI 或插件接口，编辑器里的 `.pvue` 诊断可以由后续扩展调用 `pvue check` 来展示；虚拟源码与分段位置映射也是为这一步准备的。

## 语法高亮 / VS Code 扩展

`packages/pvue-vscode` 使用 [monogram](https://github.com/johnsoncodehk/monogram) 定义 `.pvue` 语法并生成 TextMate 语法：

- `syntaxes/pvue.tmLanguage.json`：`.pvue` 顶层块、模板标签、指令、`{{ }}` 插值
- `syntaxes/python-pvue.tmLanguage.json`：内嵌的 Python 语法（`source.python.pvue`）
- `languages/pvue-language-configuration.json`：VS Code 语言配置

在 VS Code 中打开 `packages/pvue-vscode` 目录，按 `F5` 启动 Extension Development Host，打开任意 `.pvue` 文件即可看到语法高亮。

# 进度

- [x] computed
- [x] watch
- [x] reactive
- [x] ref
- [x] renderer

# 一些成果

示例应用：[examples/todo_app.pvue](examples/todo_app.pvue)（入口 [examples/todo_app.py](examples/todo_app.py)），用 `.pvue` 单文件组件和响应式状态驱动 PySide6 界面，包含计数器、进度统计、任务增删和 keyed 列表重排：

![PyVue Tasks 示例应用](docs/demo.png)

![交互演示](docs/demo.gif)

```bash
# 运行示例应用
uv run python examples/todo_app.py

# 生成 README 中的截图
QT_QPA_PLATFORM=offscreen QT_SCALE_FACTOR=2 uv run python examples/todo_app.py --screenshot docs/demo.png
```

# License

[MIT](https://opensource.org/licenses/MIT)
