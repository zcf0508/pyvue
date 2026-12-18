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
```

在 CI 或没有显示器的环境中，可以显式设置：

```bash
QT_QPA_PLATFORM=offscreen uv run pytest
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

# 进度

- [x] computed
- [x] watch
- [x] reactive
- [x] ref
- [x] renderer

# 一些成果

![根据 vnode 生成 pyqt 界面](https://dubai-1254282834.cos.ap-nanjing.myqcloud.com/Snipaste_2022-05-26_18-21-52.png?imageMogr2/format/webp)
![click 事件演示](https://dubai-1254282834.cos.ap-nanjing.myqcloud.com/click.gif)
![声明式组件](https://dubai-1254282834.cos.ap-nanjing.myqcloud.com/Snipaste_2022-05-31_16-45-25.png?imageMogr2/format/webp)

# License

[MIT](https://opensource.org/licenses/MIT)
