# PyQt6 / PySide6 液态玻璃控件库

[English](README.md) | **简体中文**

![PyQt6](https://img.shields.io/badge/PyQt6-6.6%2B-41CD52?logo=qt&logoColor=white)
![PySide6](https://img.shields.io/badge/PySide6-6.6%2B-3B82F6?logo=qt&logoColor=white)
[![PyPI](https://img.shields.io/pypi/v/liquid-glass-pyqt6)](https://pypi.org/project/liquid-glass-pyqt6/)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-blue)
[![CI](https://github.com/Xinzhe99/liquid-glass-pyqt6/actions/workflows/ci.yml/badge.svg)](https://github.com/Xinzhe99/liquid-glass-pyqt6/actions/workflows/ci.yml)

为 PyQt6 打造的液态玻璃控件库，提供三种接入层级：零改动换肤、原生 `Liquid*` 控件替换，
以及基于单一共享 OpenGL 3.3 上下文的全着色器画布。着色器、弹簧与光学参数移植自
[bilalgursen/liquid-glass](https://github.com/bilalgursen/liquid-glass)（MIT）。

![60fps 演示](docs/images/showcase.webp)

![升级前后对比](docs/images/before_after.png)

![画廊](docs/images/gallery.png)

## 无边框窗口（五行代码）

```python
from liquid_glass import LiquidFramelessWindow, LiquidPushButton

win = LiquidFramelessWindow(title="Studio", theme="auto")
win.setCentralWidget(LiquidPushButton("Export"))
win.resize(880, 560)
win.show()
```

## 三层架构选型

| 层级 | API | 适合场景 | 需要 OpenGL 3.3？ |
| --- | --- | --- | --- |
| 0. 零改动换肤 | `apply_glass(app)` / `install_liquid_glass(app)` | 一行代码现代化已有大型 PyQt6 应用 | 否（纯 QSS/QPainter） |
| 1. 原生控件替换 | `LiquidPushButton`、`LiquidSlider`、`LiquidFloatingBar` 等，可选 `GlassHost` | 保持 Qt 基类、信号与 `objectName` 的直接替换；可选真实 GL 折射 | 可选（QPainter 为默认回退） |
| 2. 全着色器画布 | `GlassScene` + `Glass*` 控件 | 主界面/动效场景：单 GL 上下文、高帧率弹簧物理 | 是（每个场景一个上下文） |

已有应用迁移见 [docs/MIGRATION.md](docs/MIGRATION.md)；真实案例见
[docs/OPENFOCUS_MIGRATION.md](docs/OPENFOCUS_MIGRATION.md)。每个控件的可复制示例见
[docs/COOKBOOK.md](docs/COOKBOOK.md)，接口约定见 [docs/API.md](docs/API.md)。

## 安装与运行

需要 Python 3.10+，以及 PyQt6 **或** PySide6（二选一，自动探测；
`LIQUID_GLASS_QT_API=pyside6` 可强制）。PySide6 安装方式：

```sh
pip install --no-deps liquid-glass-pyqt6
pip install PySide6
```

```sh
pip install liquid-glass-pyqt6
python -m liquid_glass.gallery   # 交互式画廊（三页）
liquid-glass                     # 同上的控制台入口
```

从源码检出运行：

```sh
pip install PyQt6
git clone https://github.com/Xinzhe99/liquid-glass-pyqt6.git
cd liquid-glass-pyqt6
python demo.py                   # 仓库根目录的画廊
python demo.py --page b          # 从第二页开始
python examples/widget_gallery.py  # 被换肤的普通 Qt 控件
python demo.py --shot out.png 2  # 离屏渲染（2x），不弹窗
python -m unittest discover -s tests
```

## 在你的应用中使用

`GlassScene` 是一个普通的 `QOpenGLWidget`：放进任意布局，传入控件列表与页面绘制函数即可。

```python
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QApplication
from liquid_glass import GlassButton, GlassScene, GlassSwitch, request_glass_surface_format


def paint_page(p: QPainter) -> None:
    p.fillRect(p.viewport(), QColor("#12141a"))


request_glass_surface_format()  # 在 QApplication 之前：3.3 core profile
app = QApplication([])
scene = GlassScene(
    paint_page,
    [
        GlassButton(QRectF(40, 60, 190, 60), "Save"),
        GlassSwitch(QRectF(260, 76, 64, 28), on=True),
    ],
    theme="dark",
    surface=QColor("#12141a"),
)
scene.resize(760, 360)
scene.show()
app.exec()
```

控件都是带信号的 Qt 对象（`clicked`、`toggled(bool)`、`valueChanged(float)` 等），
用法与普通 Qt 控件一致。原生控件替换层可直接把 `QPushButton` 换成 `LiquidPushButton`
（别名 `LiquidButton`），或调用 `install_liquid_glass(app)` 一键换肤并渐进升级单个控件
（`upgrade_widget(w)`）。

## 工作原理

- **一个引擎**：只有 `GlassScene` 持有 GL 上下文；页面上每个控件都由同一个透镜程序绘制，
  如上游套件的共享运行时。
- **页面快照**：页面先用 `QPainter` 绘制一次；每个控件取其下方那块页面像素作为背景，
  再绘制自己的背层（轨道、填充）与前层（文字、图标、光标、焦点环）。
- **透镜着色器**：`lens.frag` 是上游控件着色器——SDF 圆角盒、斜面高度场、色散折射、
  mip 模糊背景、磨砂、边缘光、焦散、内侧阴影与投影。
- **弹簧而非补间**：阻尼弹簧积分器驱动形变；静止时动画定时器完全停止，零功耗。
- **无需 GL 绑定库**：PyQt6 不向 Python 暴露 GL 函数表，`liquid_glass/gl.py` 用 ctypes
  加载之（Windows: opengl32 + `wglGetProcAddress`；Linux: libGL；macOS: OpenGL 框架）。
- **三端一致的文字**：内置 Inter 字体（OFL）配合各平台 CJK 回退链，Windows/Linux/macOS
  度量与绘制一致。

## 性能

细节见 [docs/internal/SPEC.md](docs/internal/SPEC.md) §6 的实测记录。要点：背/前层各自版本化
（只有动画中的控件重新上传）、页面纹理全局共享、静止零绘制零上传；图集 + 实例化合批与
程序化轨道/数字进一步把稳态绘制调用压到个位数。

## 仓库布局

| 路径 | 内容 |
| --- | --- |
| `liquid_glass/runtime.py` | `GlassRuntime`、`Page`、`LensView`：着色器、纹理、透镜绘制 |
| `liquid_glass/scene.py` | `GlassScene`、事件路由、焦点、模态路由 |
| `liquid_glass/qt_widgets.py` | `Liquid*` 原生控件 + `GlassHost`/`GlassOverlay` |
| `liquid_glass/style.py` | `apply_glass`、`glass_qss`、`glass_palette`：普通控件换肤 |
| `liquid_glass/compat.py` | `install_liquid_glass`、`upgrade_widget`：一键迁移 |
| `liquid_glass/physics.py` | 弹簧、光学参数、`pressed_lens` |
| `liquid_glass/tokens.py` | 亮/暗玻璃色板（Design Token） |
| `liquid_glass/gl.py` | ctypes OpenGL 调用 |
| `examples/` | 按钮预览、嵌入、基准测试、换肤画廊 |
| `tests/` | 交互、场景路由与离屏渲染测试 |
| `docs/internal/` | 内部开发记录（架构 SPEC、审计数据） |

## 上游对齐说明

着色器、弹簧积分器、光学参数、主题 Token 与控件比例来自上游套件；PyQt6 移植的差异在于
托管方式：控件是单个场景内绘制的对象而非 DOM 节点，页面是 `QPainter` 快照。
上游文档中的每个组件都有对应实现，另有原生 QWidget 层与皮肤层适配已有 Qt 应用。
