# OpenFocus 低成本迁移指南（liquid-glass-pyqt6）

> **Case Study: Migrating a Real-World PyQt6 App (OpenFocus)** — 本页保留为真实生产案例，
> 描述把一个大型 PyQt6 应用低成本迁移到 liquid-glass 的完整过程；库本身不依赖 OpenFocus。

基于对 OpenFocus 仓库（https://github.com/Xinzhe99/OpenFocus）的真实 AST 盘点：
`tools/audit_openfocus.py` 扫描 692 个 Python 文件，45 个 QtWidgets 控件类、
175 个自定义 QWidget 子类。完整数据见 `docs/internal/OPENFOCUS_AUDIT.md` 与
`docs/internal/openfocus_widget_inventory.json`，本指南只给迁移动作。

## 盘点要点

- 高频控件：`QLabel` 372、`QDialog` 104、`QPushButton` 100、`QComboBox` 97、
  `QMessageBox` 91、`QLineEdit` 89、`QListWidget` 85、`QCheckBox` 79、
  `QScrollArea` 70、`QSlider` 66、`QMainWindow` 48、`QSpinBox` 46、
  `QProgressBar` 40、`QDialogButtonBox` 38、`QMenu` 35、`QSplitter` 31、
  `QRadioButton` 29、`QTabWidget` 24、`QGroupBox` 19、`QDoubleSpinBox` 16、
  `QToolButton` 15、`QPlainTextEdit` 15、`QFileDialog` 12、`QProgressDialog` 11、
  `QStackedWidget` 11、`QFontComboBox` 8、`QTextEdit` 8、`QColorDialog` 6、
  `QTableWidget` 5、`QInputDialog` 3、`QStatusBar` 3、`QTreeWidget` 2。
- 未直接导入但经样式/内部使用：`QScrollBar`（仅在 `ui/styles.py` 的 QSS 中）、
  `QToolBar`（浮动条为自定义 QWidget，非 QToolBar）。
- 控制通道契约：`setProperty("controlId", …)` 98 处、引用 122 处文件点位；
  `core/control/server.py` 用 `findChild(QLineEdit, "fileNameEdit")` 等按
  objectName 查找对话框控件。**Liquid\* 替换保持 Qt 基类、objectName、
  controlId 与信号名不变**，`openfocus ctl`（`ui.tree/find/click/set/trigger`、
  screenshot）无需任何改动。
- 样式入口：`ui/styles.py:build_stylesheet()` 拼装 TW 字典驱动的 QSS，
  `GLOBAL_DARK_STYLE`/`get_theme_style()` 对外。迁移时在其外层叠加本库样式。
- 12 语言：`locales/catalog/base/{de,en,es,fr,it,ja,ko,nl,pl,pt,ru,zh}.json`
  —— 中/日/韩必须有跨平台回退链（本库已内置，见下）。

## 第 0 级：零代码（5 分钟）

在 `main.py` 创建 QApplication 后、主窗口显示前：

```python
from liquid_glass.compat import install_liquid_glass

install_liquid_glass(app, theme="dark", accent="#3291FF")
# 或针对主窗口（会额外创建 GlassHost 并标记整棵控件树）:
install_liquid_glass(main_window, theme="dark")
```

效果：`apply_glass` 的 palette + `glass_qss` 全量皮肤（按钮/字段/视图/菜单/
工具栏/状态栏/分栏柄/日历/MDI/对话框等，含 `QScrollBar` 内部滚动条）+
`GlassStyle` 绘制箭头/勾选指示；字体规则自动注册
`Inter → Microsoft YaHei UI / Yu Gothic UI / Malgun Gothic`（Windows）、
`PingFang SC / Hiragino Sans / Apple SD Gothic Neo`（macOS）、
`Noto Sans CJK SC/JP/KR`（Linux），12 语言不再出现方块字。

注意与现有 `GLOBAL_DARK_STYLE` 的关系：二者都是样式表，**后设置的生效**。
推荐顺序：先 `setStyleSheet(GLOBAL_DARK_STYLE)`（保留应用专属规则），
再调用 `install_liquid_glass(..., extra_qss=<GLOBAL_DARK_STYLE>)`，
或把 glass_qss 作为底、GLOBAL 作为 extra_qss 叠加。逐文件验证 objectName
选择器（如 `primaryButton`、`dialogButtonBar`、84 个自定义名称）在
glass_qss 中没有同名冲突规则。

## 第 1 级：逐控件替换（机械改动）

类名替换表（签名/信号完全一致，构造参数不变）：

| OpenFocus 现用 | 替换为 |
| --- | --- |
| `QPushButton` | `LiquidPushButton`（别名 `LiquidButton`） |
| `QToolButton` | `LiquidToolButton` |
| `QSlider` / `QSpinBox` / `QDoubleSpinBox` | `LiquidSlider` / `LiquidSpinBox` / `LiquidDoubleSpinBox` |
| `QCheckBox` / `QRadioButton` | `LiquidCheckBox` / `LiquidRadioButton`（开关：`LiquidSwitch`） |
| `QComboBox` / `QFontComboBox` | `LiquidComboBox` / `LiquidFontComboBox` |
| `QLineEdit` / `QTextEdit` / `QPlainTextEdit` | `LiquidLineEdit` / `LiquidTextEdit` / `LiquidPlainTextEdit` |
| `QProgressBar` | `LiquidProgressBar`（`maximum==0` 即 busy shimmer） |
| `QListWidget` / `QTableWidget` / `QTreeWidget` 及 View 版 | `Liquid*` 同名 |
| `QTabWidget` / `QStackedWidget` / `QGroupBox` / `QFrame` | `Liquid*` 同名 |
| `QSplitter` | `LiquidSplitter`（手柄悬停亮起） |
| `QScrollArea` / `QScrollBar` | `LiquidScrollArea` / `LiquidScrollBar` |
| `QDialog` / `QMessageBox` / `QProgressDialog` / `QInputDialog` | `Liquid*` 同名（静态方法保留） |
| `QFileDialog` / `QColorDialog` / `QFontDialog` | `Liquid*`（非原生对话框，样式完全生效；`folderPathEdit` 等钩子保留） |
| `QDateEdit` / `QTimeEdit` / `QDateTimeEdit` / `QCalendarWidget` | `Liquid*` 同名（P2 补齐） |
| `QDial` / `QLCDNumber` / `QKeySequenceEdit` / `QCommandLinkButton` | `Liquid*` 同名（P2 补齐） |
| `QMenu` / `QMenuBar` / `QToolBar` / `QStatusBar` | `Liquid*` 同名 |
| `QLabel` | `LiquidLabel`（`role` 属性：muted/accent/danger/success） |

已有实例就地升级（不换类）：

```python
from liquid_glass.compat import upgrade_widget
upgrade_widget(my_slider)                    # 标记 + 主题属性
upgrade_widget(my_slider, swap_class=True)   # 同基类的就地换类（失败自动保留原类）
```

## 第 2 级：画布悬浮 HUD（OpenFocus 核心收益）

图像画布类自定义控件（`widgets/wipe_compare.py:WipeCompareWidget`、
`widgets/compare_canvas.py`、`dialogs/retouch.py:_RetouchCanvas`、
`dialogs/depth_measurement.py:DepthMeasurementCanvas`、
`widgets/depth_surface.py`、`dialogs/live_preview.py:LivePreviewCanvas`）
上悬浮的工具条/参数浮层：

```python
from liquid_glass import GlassHost, LiquidFloatingBar, LiquidButton

host = GlassHost.for_window(main_window)
hud = LiquidFloatingBar(canvas_host)          # 绝对定位在画布容器上
hud.layout().addWidget(LiquidButton("Wipe"))
hud.move(24, 16); hud.resize(hud.sizeHint()); hud.show()
host.attach(hud)
# 画布图像变化时（预览刷新节流后）：
host.set_backdrop_image(current_preview_qimage)   # GL 辅助时真实折射图像
# 或抓取窗口当前画面（自动隐藏 HUD 与被辅助控件）：
host.capture_backdrop()
# 可选：让 HUD 的玻璃由共享 GL 透镜绘制
host.set_assisted(hud, True)
```

浮动条默认即是磨砂玻璃外观（QPainter 绘制）；GL 辅助开启后由与场景层
同一套 `lens.frag` 折射底层图像。无 OpenGL 3.3 的环境自动回退到前者。

## 逐文件清单（按盘点文件归属）

- `main.py`：app 创建后加 `install_liquid_glass(app, ...)`；主窗口构造后
  再以主窗口为目标调用一次（拿 GlassHost）。
- `ui/styles.py`：保留 `build_stylesheet`，在其结果外叠加
  `glass_qss(theme, accent, font_fallbacks=None)`；84 个 objectName 选择器
  逐一核对不冲突（`docs/internal/openfocus_widget_inventory.json:object_names`）。
- `ui/menus.py`、`ui/status_bar.py`、`ui/progress.py`：`QMenu/QStatusBar/
  QProgressBar` → `Liquid*`；`WorkspaceStatusBar` 等自定义子类保持，
  只加 `upgrade_widget`/换基类。
- `ui/right_panel.py`、`ui/algorithm_parameters.py`、`ui/_qt_builders.py`：
  参数行控件按替换表换 `Liquid*`；`_ParamSliderRow`、`PreviewFrameSlider`
  等自定义滑杆保留子类，把基类换成 `LiquidSlider`。
- `widgets/*`（canvas_input、compare_canvas、wipe_compare、depth_surface、
  magnifier_label、output_list、stepper、workspace 等）：画布本体不换类；
  悬浮工具用 `LiquidFloatingBar` + `GlassHost`（见第 2 级）；
  `WorkspaceSplitter` 换基类 `LiquidSplitter`。
- `dialogs/*`（batch、compare、retouch、depth_measurement、live_preview 等
  104 处 QDialog）：基类换 `LiquidDialog`，消息/进度/输入换 `Liquid*`；
  `folderPathEdit` 等 objectName 勿改。
- `core/control/*`：**无需改动**。回归：`openfocus gui --control` 启动后
  `openfocus ctl ui.tree`、`openfocus ctl screenshot` 应与迁移前一致。

## 验证命令

```bash
# 本库验收（迁移前后各跑一次）
ruff check .
python -m unittest discover -s tests -v
python examples/bench.py 120 1.5
python tools/visual_qa.py --out artifacts/visual_qa --verify-occlusion

# 重新盘点 OpenFocus（确认无遗漏类别）
python tools/audit_openfocus.py <OpenFocus checkout> --out docs

# OpenFocus 侧回归（其仓库根目录）
openfocus gui --control
openfocus ctl ping
openfocus ctl ui.tree
openfocus ctl screenshot
```

`tools/visual_qa.py` 生成的 `openfocus_workbench.png` 是模拟主界面
（菜单/工具栏/左列表/中央画布+悬浮HUD/右参数面板/状态栏进度），
可作为迁移前后的视觉对照基准。
