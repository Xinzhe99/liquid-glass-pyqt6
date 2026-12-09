# Liquid Glass for PyQt6 & PySide6

[English](README.md) | **简体中文**

![PyQt6](https://img.shields.io/badge/PyQt6-6.6%2B-41CD52?logo=qt&logoColor=white)
![PySide6](https://img.shields.io/badge/PySide6-6.6%2B-3B82F6?logo=qt&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10%E2%80%933.13-3776AB?logo=python&logoColor=white)
![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)
![License](https://img.shields.io/badge/license-MIT-blue)
[![CI](https://github.com/Xinzhe99/liquid-glass-pyqt6/actions/workflows/ci.yml/badge.svg)](https://github.com/Xinzhe99/liquid-glass-pyqt6/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/liquid-glass-pyqt6)](https://pypi.org/project/liquid-glass-pyqt6/)

> 为 PyQt6 与 PySide6 打造的 Apple 风格液态玻璃 UI 库——单一共享 OpenGL 3.3 透镜着色器、原生无边框窗口、零遮挡控件与自动 QPainter 降级。

![60fps 演示——实时折射](docs/images/showcase.webp)

![对比图——原生 Qt 与 Liquid Glass](docs/images/before_after.png)

## 为什么选 Liquid Glass

- **真实光学物理，而非半透明 QSS 糊弄。** SDF 圆角盒与超椭圆（squircle）
  边缘、斜面高度场、色散折射、mip 模糊磨砂、边缘高光、焦散、内侧阴影，
  外加随光标移动的高光。
- **快且轻。** 静止时每帧 `0` 次纹理上传（动画定时器完全停止）、图集 +
  实例化合批后整个画廊 ≤3 次绘制调用/帧 <!-- ORCHESTRATOR_FILL: draw_calls -->、
  1800×1500 下 GPU 帧耗时 0.36–0.58 ms <!-- ORCHESTRATOR_FILL: gpu_ms -->、
  视觉一致性门禁 SSIM 0.997 <!-- ORCHESTRATOR_FILL: ssim -->。只有发生变化的
  透镜才重绘。
- **原生感的无边框窗口（Windows / macOS / Linux）。** 标题栏悬浮叠在内容
  之上而不占布局空间，带最小化/最大化/关闭窗口控制按钮；Windows 11 的 Mica/Acrylic
  与沉浸式深色模式、macOS 的原生透明标题栏与交通灯、Linux 的系统拖拽一应
  齐全，所有平台调用失败都静默降级。
- **即插即用，双绑定就绪。** 同一套代码经由单一 shim 同时支持 **PyQt6**
  与商用友好的 **PySide6（LGPL）**；老应用一行换肤、原生 `QWidget` 直接
  替换且保持基类/信号/`objectName`，OpenGL 3.3 不可用时自动
  `QPainter` 降级，无需重写。

## 三层选型

十秒选对接入方式：

| 层级 | 入口 | 适合场景 | 需要 OpenGL 3.3？ |
| --- | --- | --- | --- |
| **1. 零改动换肤** | `install_liquid_glass(app)` / `apply_glass(app)` | 一行代码现代化已有大型 PyQt6/PySide6 应用 | 否（纯 QSS/QPainter） |
| **2. 原生控件 + 无边框窗口**（标准桌面软件推荐，如 OpenFocus） | `LiquidFramelessWindow` + `Liquid*` 控件 + 可选 `GlassHost` | 保持 Qt 基类、信号与 `objectName` 的直接替换；值得的地方用 `GlassHost` 辅助真实 GL 折射 | 可选（默认 QPainter 回退，`GlassHost` 按需启用 GL） |
| **3. 全画布着色器** | `GlassScene` + `Glass*` 控件 | 主界面/动效场景：单 GL 上下文、高帧率弹簧物理 | 是（每个场景一个上下文） |

## 30 秒快速上手

```sh
# PyQt6（默认绑定）
pip install liquid-glass-pyqt6

# 改用 PySide6 时加 --no-deps，避免 pip 同时把 PyQt6 拉进来；
# 一个环境只装一种 Qt 绑定，切勿混装。
pip install --no-deps liquid-glass-pyqt6
pip install PySide6

# 先看效果
liquid-glass            # 交互式画廊（三页）
liquid-glass-doctor     # 诊断绑定、后端、GL 与字体
```

```python
import sys

from liquid_glass import LiquidFramelessWindow, LiquidPushButton
from liquid_glass._qt import QApplication

app = QApplication(sys.argv)
win = LiquidFramelessWindow(
    title="Studio",
    theme="auto",  # 跟随系统深/浅色
    overlay_title_bar=True,  # 标题栏悬浮在内容之上，不占布局
    # 近似隐形标题栏变体：title_bar_style="invisible", show_title=False
    # （见 docs/API.md「Frameless windows and title bars」）。
)
win.setCentralWidget(LiquidPushButton("Export"))
win.resize(880, 560)
win.show()
sys.exit(app.exec())
```

`liquid_glass._qt` 会导出当前绑定（PyQt6 或 PySide6）的
`QApplication`，所以同一段代码在两个绑定上原样运行。需要强制指定绑定时
设置 `LIQUID_GLASS_QT_API=pyqt6|pyside6`。

**从源码检出运行**（Python 3.10–3.13）：

```sh
pip install PyQt6
git clone https://github.com/Xinzhe99/liquid-glass-pyqt6.git
cd liquid-glass-pyqt6
python demo.py                  # 仓库根目录的画廊
python demo.py --page b         # 从第二页开始
python examples/first_app.py    # 最小 GlassScene 示例
python examples/widget_gallery.py  # 被换肤的普通 Qt 控件
python demo.py --shot out.png 2 # 离屏渲染（2x），不弹窗
python -m liquid_glass.doctor   # 环境/后端诊断
python -m unittest discover -s tests
```

## 跨平台支持

| 平台 | 原生特效 | 标题栏行为 | 降级方式 |
| --- | --- | --- | --- |
| Windows 11 | DWM 系统背景——Mica / Acrylic / Tabbed（默认 `backdrop="mica"`）——加沉浸式深色模式与圆角窗口 | 无边框 + 半透明悬浮标题栏与最小化/最大化/关闭控制按钮；边缘/系统缩放、双击最大化 | 某种背景类型不可用时静默返回 `False`，接管半透明 QPainter 观感 |
| Windows 10 | 尝试经 DWM 设置沉浸式深色模式；Win11 专有背景可能被拒绝 | 同样的无边框悬浮标题栏与控制按钮 | 半透明窗体背景 + QPainter 玻璃，永不崩溃 |
| macOS（Apple Silicon 与 Intel 通用） | 经 `libobjc` 设置透明原生标题栏、全尺寸内容视图、隐藏标题文字 | 原生交通灯位置不变，不创建自定义控制按钮 | 运行时调用失败时退回普通标题窗口 |
| Linux（X11） | 无边框窗口半透明背景 | 系统拖拽（`startSystemMove`），失败时回退到普通偏移拖拽；自定义标题栏带控制按钮 | 偏移拖拽 / 标准无边框窗口 |
| Linux（Wayland） | 合成器允许时启用半透明背景 | 平台插件支持时系统移动，否则回退偏移拖拽 | 标准无边框窗口；特效按设计为尽力而为 |
| 无界面 / CI / 远程桌面 / 无 GL 3.3 | 不强制创建 GL 上下文 | 标题栏是普通 `QWidget`，无 GL 也可绘制 | 自动 QPainter 渲染（`LIQUID_GLASS_BACKEND=qpainter` 可强制）；用 `liquid-glass-doctor` 查看探测结果 |

只要用到 `GlassScene`/`GlassOverlay`，务必在构造 `QApplication`
**之前**调用 `request_glass_surface_format()`——Qt 在第一个上下文创建时
就锁定默认表面格式。远程桌面、无界面与冻结打包（PyInstaller/Nuitka）
等细节见 [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)。

## 核心特性

- **自定义主题 + 系统深浅色自动联动。** `theme="auto"`（别名
  `"system"`）跟随操作系统配色，`apply_glass`、`install_liquid_glass`、
  `GlassScene` 与 `LiquidFramelessWindow` 都会自动重新应用。用
  `extend_theme("dark", accent="#FF6B35")` 派生色板、用
  `register_theme("brand", tokens)` 注册发布（`"auto"`/`"system"` 为
  保留名）。全应用字体链由 `set_font_families([...])` 设置（默认内置
  Inter + 平台 CJK 回退）。
- **减弱动态与全键盘导航。** `set_reduced_motion(True)` 让弹簧直接到位
  而非动画（或设环境变量 `LIQUID_GLASS_REDUCED_MOTION=1`），同时关闭
  光标随动高光。`GlassScene` 带可见焦点环：`Tab`/`Shift+Tab` 循环、
  `Space`/`Enter` 激活、方向键调节滑杆/分页/步进/下拉、`Escape` 关闭
  弹窗。原生 `Liquid*` 控件就是普通 `QWidget`，无障碍名称照常设置。
- **`RenderQuality` 三档。** `scene.set_quality(RenderQuality.ULTRA)` 在
  显存/带宽与保真度之间权衡：`ULTRA` 全分辨率 RGB8 页面纹理；`BALANCED`
  （默认）RGB8 清晰层 + 半分辨率折射层；`PERFORMANCE` RGB565、0.375×、
  关闭色散。`GlassHost.set_quality` 对悬浮层做同样的事。
- **Squircle 与随动高光。** `set_default_corner_style("squircle")` 全局
  切换为超椭圆角（单个控件可用 `GlassOptics(corner_style="squircle")`，
  `"round"` 切回默认）。光标随动边缘高光默认开启（`Glass*` 控件与
  `Liquid*` 控件的 `control.specular_follow = True`），单个控件设为
  `False` 即可关闭。
- **后端与环境变量。** `set_backend("auto"|"opengl"|"qpainter")` /
  `get_active_backend()` 或 `LIQUID_GLASS_BACKEND=...` 选渲染后端；
  `auto` 会识别 Windows 远程桌面会话（`LIQUID_GLASS_FORCE_GL=1` 可
  强制）。`LIQUID_GLASS_QT_API=pyqt6|pyside6` 强制 Qt 绑定（否则自动
  探测——两种绑定绝不能同进程导入）。`liquid-glass-doctor` 打印探测
  状态。完整参考见 [docs/API.md](docs/API.md)。

## 性能

开发机实测（共享 Windows 主机，三次运行中位数）：画廊单帧用
`python examples/bench.py 120 1.5`，场景套件用
`python tools/bench_suite.py`。下表为 final-1 刷新前的最近记录值，
合入时会重新实测回填。

| 指标 | 数值 | 说明 |
| --- | --- | --- |
| GPU 帧耗时（画廊单滑杆动画，1800×1500） | 0.36–0.58 ms/帧 <!-- ORCHESTRATOR_FILL: gpu_ms --> | 缓存层模式；全量重传为 5.0 ms、30 次上传/帧 |
| 绘制调用 | ≤3 次/帧 <!-- ORCHESTRATOR_FILL: draw_calls --> | 图集 + 实例化合批，覆盖全画廊 |
| 静止时上传 | 0 次/帧 | 动画定时器完全停止；空闲透镜纹理自动逐出 |
| QPainter 回退（网格场景） | ~6.5 ms <!-- ORCHESTRATOR_FILL: qpainter_ms --> | `bench_suite.py` 的 `qpainter_grid`，整窗合成 pixmap 缓存 |
| 显存（画廊场景） | ~16.5 MB <!-- ORCHESTRATOR_FILL: vram_mb --> | `bench_suite.py` 的 `scene_gallery` 估算 |
| 视觉一致性（相对基线 SSIM） | 0.997 <!-- ORCHESTRATOR_FILL: ssim --> | 门禁为 0.995 |
| 代码规模 | `liquid_glass/` 内 Python 共 15,806 行 <!-- ORCHESTRATOR_FILL: total_lines --> | 在 `cc432ce` 计数；纯 Python 核心，可选 C 加速器 |

省下来的开销来自套件的成本模型：背/前层各自带版本戳（只有动画中的
控件重新上传）、页面纹理缓存且全局共享——控件采样同一张 `uPage`
纹理，不再各自烘焙副本——`QImage` 行直接从内存上传，静止即停。
着色器在透镜外直接早退（不采样、不算高光；透镜之外只输出控件自身
层与柔和投影，因此控件不会遮挡兄弟节点）、SDF 求值从 6 次降到
3 次，并捕获弹窗下方真实帧缓冲让其折射身下内容。只有变化的透镜重绘，
且按新旧矩形并集裁剪。设备像素比上限为 2，与上游一致。

诚实边界：动画期间帧耗时由透镜着色器内的填充率决定（每个透镜像素
都要做模糊、折射与色散），下限是着色面积而非 Python——CPU 侧已降到
单透镜上传与 uniform 提交成本。静止时（玻璃界面的大部分时间）循环
完全停止。

## 控件一览

`GlassScene` 控件是带信号的 Qt 对象（`clicked`、`toggled(bool)`、
`valueChanged(float)`、`currentChanged(int)`、`confirmedChanged(bool)`、
`accepted`/`rejected`、`textChanged(str)`、`returnPressed(str)`），像
普通 Qt 控件一样连接信号，或传入 `on_clicked=` 风格回调。
`GlassScene` 另有 `add_control`、`remove_control`、`set_theme`。

![画廊](docs/images/gallery.png)

| 动词 | 组件 | 说明 |
| --- | --- | --- |
| Press | `GlassButton` | 指针下膨胀的玻璃药丸，弹簧按压，可被拉着跟随指针。 |
| Share | `GlassButtonGroup` | 相关操作收进同一块玻璃，带分隔。 |
| Hold | `GlassCard` | 磨砂窗格托住内容，边缘弯折滑过其后的画面。 |
| Flow | `GlassBadge` | 单词徽章，文字落在玻璃内。 |
| Flip | `GlassSwitch` | 轨道配磨砂旋钮，跨越时膨胀为透明透镜；可拖可甩。 |
| Tick | `GlassCheckbox` | 凹槽盒上盖透明玻璃帽，勾选自行绘出。 |
| Slide | `GlassSlider` | 白色药丸按住时张开为宽透镜，带挤压拉伸。 |
| Drag | `GlassSlideToConfirm` | 把玻璃滑块拖到尽头执行一次慎重操作。 |
| Travel | `GlassTabs` | 分段控件，选择以透镜行进并放大所经之处。 |
| Rise | `GlassDialog` | 磨砂窗格在变暗的页面上升起；模态，带确定/取消。 |
| Type | `GlassInput` | 玻璃文本框，带光标、占位符、清除按钮与剪贴板粘贴。 |
| Drop | `GlassActionButton` | 箭头水滴：按下融为加载圈，再化为对勾。 |
| Unfold | `GlassSelect` | 触发后展开列表，列表是同一块玻璃。 |
| Unroll | `GlassDropdownMenu` | 触发器下方的动作菜单。 |
| Bud | `GlassPopover` | 任意内容装进从触发器展开的小表面。 |
| List | `GlassMenu` | 带快捷键的菜单条目。 |
| Part | `GlassAccordion` | 瓷砖让开使一项展开，展开项承载透镜。 |
| Turn | `GlassDateReel` | 日期三轮在单窗格下如滚筒转动。 |
| Seek | `GlassSearch` | 搜索框向下生长出结果。 |
| Pick | `GlassRadioButton` | 圆井上盖透明帽，圆点弹入。 |
| Fill | `GlassProgressBar` | 着色填充，前缘带行进的玻璃帽。 |
| Count | `GlassSpinBox` | 玻璃步进区数字框；可输入、步进或点击。 |
| Page | `GlassScrollBar` | 轨道上细玻璃滑块；可拖、滚轮或按键。 |
| Pop | `GlassToaster` | 滑入、停留、滑出的通知。 |
| Span | `GlassRangeSlider` | 双滑块：两拇指间玻璃填充即所选区间，数值印在拇指下。 |
| Precise | `GlassDoubleSpinBox` | 玻璃浮点框：小数、负数、前后缀，箭头或按键步进。 |
| Grid | `GlassTable` | 表头与行同处一窗格；选中行是被玻璃弯折的色带，支持滚轮与方向键滚动。 |
| Ask | `GlassMessageBox` | 提示对话框：标题、消息、着色种类符号与报告结果的确认/取消。 |
| Advance | `GlassProgressDialog` | 带进度轨、百分比与取消的对话框；负值变为忙碌微光。 |

画廊共三页；`Next page →` 以色带扫过页面。

![第二页](docs/images/more.png)

![第三页](docs/images/text.png)

![按钮静止、悬停、按下状态](docs/images/button-light.png)

变暗页面上的对话框：

![对话框](docs/images/dialog.png)

## 全画布着色器（第三层）

`GlassScene` 是一个普通的 `QOpenGLWidget`：放进任意布局，传入控件
列表与页面绘制函数即可。用 `liquid_glass._qt` 导入，两绑定通用：

```python
import sys

from liquid_glass import (
    GlassButton,
    GlassScene,
    GlassSwitch,
    request_glass_surface_format,
)
from liquid_glass._qt import QApplication, QColor, QPainter, QRectF


def paint_page(p: QPainter) -> None:
    p.fillRect(p.viewport(), QColor("#12141a"))


request_glass_surface_format()  # 3.3 core，须在 QApplication 之前
app = QApplication(sys.argv)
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
sys.exit(app.exec())
```

也可从仓库直接运行 `python examples/first_app.py` 与
`python examples/embed_scene.py`（嵌入普通 Qt 窗口）。

## 工作原理

```mermaid
flowchart LR
  subgraph Scene["GlassScene (one QOpenGLWidget)"]
    Page["页面图像<br/>QPainter 快照"] --> Runtime
    Controls["GlassControls<br/>弹簧 + 状态"] --> Runtime
    Runtime["GlassRuntime<br/>单一 GL 上下文"] --> Shader["透镜着色器<br/>GLSL 330"]
    Shader --> FB[("多重采样<br/>帧缓冲")]
  end
```

- **一个引擎。** 只有 `GlassScene` 持有 GL 上下文；页面上每个控件都由
  同一透镜程序绘制，如上游套件的共享运行时。
- **页面快照。** 页面先用 `QPainter` 绘制一次；每个控件取其下方那块
  页面像素为背景，绘制自己的背层（轨道、填充、标记），前层放清晰
  内容（文字、图标、光标、焦点环）。
- **透镜着色器。** `liquid_glass/shaders/lens.frag` 是上游控件着色器：
  SDF 圆角盒、斜面高度场、色散折射、mip 模糊背景、磨砂、边缘光、焦散、
  内侧阴影与投影。
- **弹簧而非补间。** `liquid_glass/physics.py` 是套件的阻尼弹簧积分器
  与透镜变形；静止时动画定时器完全停止。
- **无需 GL 绑定库。** PyQt6 不向 Python 暴露 GL 函数表，
  `liquid_glass/gl.py` 用 ctypes 加载（Windows: opengl32 +
  `wglGetProcAddress`；Linux: libGL；macOS: OpenGL 框架）。PySide6
  走同一 shim。
- **三端一致的文字。** 内置 Inter 字体（OFL）首次绘制时注册且关闭
  hinting，Windows/Linux/macOS 度量与绘制一致，不再回退到 Segoe UI、
  SF 或 DejaVu。CI 在三系统上跑完整测试套件。
- **两条接入路。** `GlassScene` 为主界面绘制真实透镜；其余情况
  `apply_glass(app)` 用同一批 token 生成色板与样式表，让已有控件树
  无需重建即可换玻璃肤（`liquid_glass/style.py`）。

## 仓库布局

| 路径 | 内容 |
| --- | --- |
| `liquid_glass/gl.py` | ctypes OpenGL 调用 |
| `liquid_glass/runtime.py` | `GlassRuntime`、`Page`、`LensView`：着色器、纹理、透镜绘制 |
| `liquid_glass/shaders/` | 透镜片段着色器及其顶点着色器 |
| `liquid_glass/assets/fonts/` | 内置 Inter 字体（OFL），保证各平台文字一致 |
| `liquid_glass/physics.py` | 弹簧、光学参数、`pressed_lens` |
| `liquid_glass/tokens.py` | 亮/暗玻璃色板 |
| `liquid_glass/layer.py` | `GlassControl`：画布、层、光照、拉拽、指针/键盘 |
| `liquid_glass/controls.py` | 按钮、开关、复选框、滑杆、分页、滑动确认、徽章、组合、输入、对话框、搜索 |
| `liquid_glass/popups.py` | `GlassSelect`、`GlassDropdownMenu`、`GlassPopover`、`GlassMenu` |
| `liquid_glass/extras.py` | `GlassActionButton`、`GlassAccordion`、`GlassToaster`、`GlassDateReel` |
| `liquid_glass/more.py` | `GlassRadioButton`、`GlassProgressBar` |
| `liquid_glass/fields.py` | `GlassSpinBox`、`GlassScrollBar` |
| `liquid_glass/text.py` | `GlassTextEdit` |
| `liquid_glass/views.py` | `GlassListWidget` |
| `liquid_glass/ranges.py` | `GlassRangeSlider`、`GlassDoubleSpinBox` |
| `liquid_glass/tables.py` | `GlassTable` |
| `liquid_glass/prompts.py` | `GlassMessageBox`、`GlassProgressDialog` |
| `liquid_glass/widgets.py` | `GlassCard` |
| `liquid_glass/qt_widgets.py` | `Liquid*` 原生 QWidget 控件 + `GlassHost`/`GlassOverlay` |
| `liquid_glass/compat.py` | `install_liquid_glass`、`upgrade_widget`：已有应用一键迁移 |
| `liquid_glass/core/` | 核心引擎模块的再导出包 |
| `liquid_glass/style.py` | `apply_glass`、`glass_qss`、`glass_palette`：标准控件换肤 |
| `liquid_glass/scene.py` | `GlassScene`、事件路由、焦点、模态路由、页面扫掠 |
| `liquid_glass/offscreen.py` | 无窗口渲染页面到 `QImage` |
| `liquid_glass/gallery.py` | 三页画廊（`python -m liquid_glass.gallery`） |
| `demo.py` | 从仓库根目录打开同一画廊 |
| `examples/` | 首个应用、按钮预览、嵌入、基准测试、换肤画廊 |
| `tests/` | 交互、场景路由与离屏渲染测试 |

## 与上游的对齐

着色器、弹簧积分器、光学参数、主题 Token 与控件比例来自上游套件；
PyQt6/PySide6 移植的差异在托管方式：控件是单个场景内绘制的对象而非
独立 widget，页面是 `QPainter` 快照而非遍历 DOM。上游文档中的每个
组件都有对应实现（按钮、动作按钮、徽章、分页、滑动确认、开关、复选框、
滑杆、下拉、弹出菜单、浮层、菜单、搜索、手风琴、日期滚轮、通知、
对话框），另有页面扫掠，共享着色器保证观感接近。

## 生产案例与文档导航

**案例——OpenFocus。** 一款做 16 位景深合成的真实桌面软件已迁移到
Liquid Glass，且不改变其 widget 基类与信号：先
`install_liquid_glass(app)` 一键换肤，再在玻璃收益明显处换上
`LiquidFramelessWindow` 与 `Liquid*` 控件。完整走通记录（审计方法、
升级映射、踩坑）见
[docs/OPENFOCUS_MIGRATION.md](docs/OPENFOCUS_MIGRATION.md)。

| 文档 | 内容 |
| --- | --- |
| [docs/API.md](docs/API.md) | 命名/信号约定、构造器、主题、质量档位、后端、键盘 |
| [docs/COOKBOOK.md](docs/COOKBOOK.md) | 每个控件的可复制示例 |
| [docs/MIGRATION.md](docs/MIGRATION.md) | 已有 Qt 应用的通用迁移指南 |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | PySide6 的 `--no-deps`、冻结打包、Wayland/无界面、远程桌面、高 DPI |
| [docs/OPENFOCUS_MIGRATION.md](docs/OPENFOCUS_MIGRATION.md) | OpenFocus 生产迁移案例 |
| [docs/internal/SPEC.md](docs/internal/SPEC.md) | 内部开发记录与实测历史 |

参与贡献见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证与致谢

MIT。透镜着色器、弹簧常量、光学参数与控件设计移植自
[bilalgursen/liquid-glass](https://github.com/bilalgursen/liquid-glass),
Copyright (c) 2026 Bilal Abdullah Gürşen，MIT。本 PyQt6/PySide6 移植
Copyright (c) 2026 Xinzhe。内置 Inter 字体使用 SIL Open Font
License 1.1。见 `LICENSE` 与 `NOTICE`。
