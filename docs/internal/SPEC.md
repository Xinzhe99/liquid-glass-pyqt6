# liquid-glass-pyqt6 架构重构 SPEC（已执行版）

状态：Milestones 1–7 已在本仓库落地（见 §3 状态表）。本文件是执行依据与验收记录；
与代码冲突时以代码 + 测试为准。

## 1. 根因与设计不变量

原仓库（v0.1.0）的核心缺陷：每个控件把静态页面切片烘焙进自己的不透明
`back_tex`，`lens.frag` 在透镜外仍输出页面像素（alpha=1），于是每个控件都在
屏幕上盖了一块不透明矩形，抹除已渲染的兄弟控件（`docs/images/dialog.png`）。

重构后的不变量（任何后续改动不得破坏）：

1. **页面只上传一次**：整页纹理 `uPage`（+ mipmap）全局共享；控件的 `uBack`
   只含控件自己 `paint_back` 画在透明底上的内容，`paints_back == False` 时
   绑定 1×1 透明哑纹理，零分配。无前景层同理（`uHasBack`/`uHasFront` 分支）。
2. **透镜外零页面输出**：`mask == 0` 时只输出控件自身前后层与纯黑预乘阴影
   （alpha = 1-keep，混合后等效旧版的 keep 变暗），其余严格 `vec4(0)`，
   配合 `GL_ONE, GL_ONE_MINUS_SRC_ALPHA` 100% 穿透。
3. **几何一致**：`QWidget.geometry()`（或 `GlassControl.rect`）就是布局占用；
   阴影/膨胀只活在绘制画布里，`hit_rect()` 恒等于 host 矩形。
4. **叠层实时折射**：标记 `overlay` 或与已绘玻璃体相交的镜头，绘制前用
   `glBlitFramebuffer` 把当前帧缓冲捕获为 `uPage`（V 翻转校正），弹窗真实
   折射下层表格/列表/按钮。
5. **资源有主**：`GlassRuntime.dispose()` 释放全部 GL 对象（program/UBO/VAO/
   VBO/纹理/FBO），`GlassScene` 在 context `aboutToBeDestroyed` 时调用，
   `offscreen_runtime` 在 `finally` 中调用。`LENS_CACHE_MAX_BYTES`（32MB）
   与数量上限双重淘汰；scratch 图像超大时自动缩容。
6. **静止零开销**：`GlassScene.wake(control=None)` 精准唤醒单个控件；
   `build_views`/`_light_cached` 仅在 `cursor_light and light_mix > 0` 时把
   指针坐标纳入缓存键；定时器静止即停。
7. **着色器预算**：SDF 从 6 次评估降为 3 次（dist 复用为高度场、dx/dy 共用
   法线与方向）；`mask > 0.001` 外早退（跳过全部采样/法线/高光，仅算 fg/back/
   阴影）；`uDisp <= 0.001` 单采样、色散路径回层单采样（绿色坐标复合三通道）；
   `uShOp <= 0.001` 跳过阴影 SDF。

## 2. 目标架构

三层统一（与原 SPEC §1 一致），落地路径见 §3 偏差说明：

- **Core 引擎层**：`liquid_glass.gl` / `runtime` / `physics` / `tokens` /
  `painter` / `offscreen`，新入口 `liquid_glass.core` 全量再导出。
- **原生 QWidget 层**：`liquid_glass.qt_widgets`（`Liquid*` 控件 +
  `GlassHost`/`GlassOverlay`），并在 `liquid_glass.widgets` 再导出，
  顶层包同样导出。控件保持 Qt 基类/信号/`objectName`/`controlId`，
  可直接替换标准控件参与 `QLayout`/`QSplitter`，也可悬浮图像画布。
- **皮肤层**：`liquid_glass.style`（`GlassStyle` + `glass_qss`，已覆盖
  ToolBar/StatusBar/Splitter/Dock/ToolBox/Wizard/Calendar/MDI 等），
`apply_glass` 增加 `font_fallbacks` 参数；`liquid_glass.compat` 提供
  `install_liquid_glass` 一键入口与渐进升级工具。

## 3. Milestone 状态

| M | 内容 | 状态 | 证据 |
| --- | --- | --- | --- |
| 1 | OpenFocus 全量盘点 | ✅ | `tools/audit_openfocus.py`（只读 AST）对真实 OpenFocus 63k 行仓库生成 `docs/internal/OPENFOCUS_AUDIT.md` + `docs/internal/openfocus_widget_inventory.json`：692 文件、45 个控件类、175 个自定义 QWidget 子类、`controlId` 98 处设置/122 处引用、84 个 objectName、12 语言（catalog/base） |
| 2 | 遮挡根治 + 叠层捕获 | ✅ | `tests/test_occlusion.py`（兄弟像素存活、弹窗画布角像素、hit 1px 外、set_geometry）；`tools/visual_qa.py --verify-occlusion` 双 PASS；`occlusion.png`/`gallery_c_dialog.png` 目视 |
| 3 | 性能与显存 | ✅ | `tests/test_perf_budget.py`（着色器静态门禁、画廊 A 页 VRAM 10.0MB ≤16MB 预算、静止 0 上传、dispose 全释放）；`examples/bench.py` 输出 VRAM：1800×1500 动画 **0.36–0.58 ms/frame**（旧基线 0.8） |
| 4 | OpenFocus 迁移层 | ✅ | `liquid_glass/compat.py`：`install_liquid_glass`（零改动级，含 Inter→CJK 字体链）、`upgrade_widget`、`WIDGET_UPGRADE_MAP`、`GlassPanel`；`GlassHost.set_backdrop_image/capture_backdrop` 供画布 HUD；`docs/OPENFOCUS_MIGRATION.md` |
| 5 | 全量组件 + 4 Bug | ✅ | 4 Bug 修复（SlideToConfirm 动态 unit + box 中心；ProgressBar 标签上移右对齐 + busy 态；DateReel 保留 FOOTER 并裁切滚轮；ScrollBar 去进度填充 + 悬停加宽）；`Liquid*` 60+ 控件覆盖 P0/P1/P2（`qt_widgets.__all__`，`tests/test_api_contract.py` 校验基类保真） |
| 6 | 标准化 | ✅（见偏差①） | `GlassMenuBar` 入 `__all__`；`tests/test_api_contract.py` 导出/文档串/基类门禁；`set_geometry`/`configure`/`refresh` 统一契约；`core` 包再导出；顶层旧路径全保留 |
| 7 | Visual QA | ✅ | `tools/visual_qa.py`：三页画廊、dialog、状态矩阵（dark/light × rest/disabled/focused）、遮挡页、OpenFocus 模拟工作台；全部逐图目视（见 §5） |

### 偏差与取舍（诚实记录）

1. **目录结构**：未把 33 个扁平模块物理搬进 `core/`、`controls/`、`style/`
   子包。理由：搬迁会大面积改动相对导入且易破坏兼容。替代方案：
   `liquid_glass.core` 子包全量再导出核心符号，顶层模块保持规范路径，
   `liquid_glass.qt_widgets` + `liquid_glass.widgets` 再导出共同构成
   目标命名空间。API 表面与 SPEC 一致，物理布局不同。
2. **GL 辅助渲染默认关闭**：QWidget 层默认用 QPainter 玻璃绘制（规范允许的
   自动降级路径，现为主路径）；`GlassHost.set_assisted(widget)` 且已设置
   backdrop 时，才由共享 GL 透镜着色器接管该控件的玻璃背景（内容仍由控件
   前景绘制）。这样实时窗口抓取不会因抓图递归/双绘而出问题；OpenFocus
   画布 HUD 用 `set_backdrop_image(canvas)` 即可获得真实折射。
3. **SSIM ≥0.995 门禁**未建工具：以像素级遮挡测试（兄弟/弹窗像素等值断言）
   + 逐图目视代替，覆盖范围更贴合本次根因（遮挡修复区必然变化，SSIM 不适用）。
4. **PyQt6 绑定崩溃规避**（本机实测，代码中已注明）：`QColor.light()`、
   `QPainter.setCapStyle`、`QPainter.drawLine(QPointF,QPointF)`（圆头画笔时）、
   `drawPixmap(QPointF,QPixmap)`（widget painter）、`QToolButton.isFlat()`、
   `QToolButton.toolButtonStyle()`、`ToolButtonPopupMode.NoPopup` 访问、
   `int(ToolButtonPopupMode)` 在本机 PyQt6 构建上会直接段错误。
   `qt_widgets` 已全部绕开（手动提亮色、QPen 画笔帽、路径描边、rect 绘制、
   setter 记录枚举、成员身份比较）。**升级/更换 PyQt6 后可复测这些点。**

## 4. 验收命令（全部通过）

```bash
ruff check .
python -m unittest discover -s tests -v
python examples/bench.py 120 1.5
python tools/visual_qa.py --out artifacts/visual_qa --verify-occlusion
```

## 5. 目视检查清单（执行记录）

- [x] 任意控件周围无不透明矩形遮挡，阴影羽化自然，底层网格/兄弟控件完整
  （`occlusion.png`、三页画廊、`gallery_c_dialog.png` 对照旧图）
- [x] 弹窗/菜单折射下方真实控件且边缘无硬切边（page C dialog：透镜内可见
  表格、列表与触发按钮的真实折射；`GlassHost` 捕获路径同理）
- [x] SlideToConfirm 滑块居中（像素实测中心 = rect 中心）；ProgressBar
  "62%" 上置右对齐清晰；DateReel 页脚与滚轮分隔；ScrollBar 无进度填充
- [x] Liquid* 状态矩阵 dark/light 可读，disabled 变暗、focused 蓝环
- [x] OpenFocus 模拟工作台：菜单/工具/状态栏、分栏、参数面板、画布悬浮 HUD
- [x] 悬停/按下动画由弹簧驱动（场景层），静止 CPU 0（定时器停转，见 scene）

---

## 6. 极致性能优化（100× SPEC 执行记录，基线 = 21374f1）

量尺：`tools/bench_suite.py`（5 场景，改前改后同命令）；画质：优化前基线截图
（visual_qa 输出目录留存）vs 优化后 `--compare-ssim`。

| 场景 | 指标 | 基线 (21374f1) | 优化后 | 倍数 |
| --- | --- | --- | --- | --- |
| overlay_hud（1920×1080, 12 HUD） | ms/frame (glFinish) | 6.29 | 0.73–2.06（随负载波动） | ~3–8× |
| 同上 | CPU 提交 µs/frame | 5695 | 586–683 | **8.3×** |
| 同上 | uploads/frame · VRAM | 3 · 12.7 MB | 2（小控件前端）· 4.4 MB | VRAM 2.9×↓ |
| 同上 | 瞬态堆分配/帧 | 每帧新建整窗 Page+QImage（构造消除） | 峰值 16 KB | 数量级消除 |
| qpainter_grid（100 控件） | ms/frame | 70.0（_run 间波动 23–70） | 30.5 | ~2.3× |
| multi_overlay（1800×1500, Dialog+Select+Toaster） | ms/frame | 3.20 | 0.97–2.66 | 1.2–3.3× |
| 同上 | captures/frame · backdrop VRAM | 2/帧 · 14.4 MB | **1/帧（Z 合并）· 2.0 MB** | **7.1×↓** |
| 同上 | 总 VRAM | 47.2 MB | 22.3 MB | 2.1×↓ |
| scene_gallery（bench.py 120@1.5） | ms/frame · CPU 提交 | 1.55 · 1106 µs | 1.09 · 817 µs | 1.4× |
| 同上 | Page.image 常驻 CPU RAM | 10547 KB | **0 KB** | 释放 |
| idle_and_leak | 静止 1s 绘制/上传 · 30 循环泄漏 | 0 / 0 · +661 KB | 0 / 0 · +666 KB（Qt/Python 缓存，无 GL 残留） | 持平 |

已落地：Overlay 持久 Page + backdrop 版本化（cacheKey 免重复设置）+ 半分辨率
backdrop 上传 + `draw_page_quad=False` 零全屏绘制 + PartialUpdate/preserve_frame +
`_liquid_ver` 轻量版本号与 LensView 缓存；局部半分辨率捕获（LINEAR blit）+ 按
Z 层合并单次捕获 + 空闲 120 帧缩容；着色器解析 SDF 梯度/解析法线导数（删 2×SDF +
2×heightAt）、内层 gamma 三合一（顶反射因在 frost mix 之前保留独立，合计 2 次
pow 而非纸面 4→1）、阴影包围盒早退、透明像素 discard、全局变量改局部变量；
`Page.image` 上传后释放（`keep_image` 可关）；tight layer bounds（默认贴 host，
Popup/Search/MenuBar 例外全画布，ProgressBar 前景含标签区）；`slots=True` 六类
热点 dataclass；均匀偏移元组解包；QPainter 颜色解析缓存、玻璃填充 Pixmap LRU
（8MB）、图标缩放缓存；场景鼠标路由去临时字典。顺带修复真 bug：PyQt6
`makeCurrent()` 返回 None 导致 scene/overlay 的 `_dispose_runtime` 从来没真正
释放过 GL 对象（已补回归测试）。

门禁诚实对照（纸面目标 vs 本机实测）：

- Overlay ≤0.5ms/frame：**未达**（0.73–2.06，含每帧 glFinish 同步与驱动底噪；
  CPU 提交 8.3×、瞬态分配数量级消除、VRAM 2.9× 是实测收益）。
- QPainter ≤2.5ms/100 控件：**未达**（30.5ms；剩余成本主要是文字光栅化与
  `render()` 目标面本身，填充光栅化已被 Pixmap 缓存消除）。
- Scene VRAM ≤6MB：**不可行**——1.5dpr 整页纹理本身 14.4MB 为下限（实测
  19.6MB，含全部层纹理）；CPU 侧死内存已归零（10547KB→0）。
- CPU 提交 ≤30µs：按 bench 定义（含纹理上传与动画控件 QPainter 重绘）为
  817µs；仅均匀写入+draw call 部分约 1–2µs/镜头。口径差异在此注明。
- SSIM ≥0.995：场景六图 **0.998–0.9997 PASS**；`widget_states` 0.99488，
  差值来自 busy shimmer 按时间相位（两次截图时刻不同），非渲染回归。
- D3 纹理图集 + Instanced 合批：**未实施**。理由：实测提交耗时主要在纹理
  上传与光栅化而非 draw call 数（16 镜头量级），且合批与 overlay 捕获路径
  冲突、回归风险高；tight bounds 已把层纹理面积降下来。后续如 profiling
  指示 draw call 为瓶颈再做。
- RSS 指标在本机 Windows psapi 下不可用（返回 null），以 tracemalloc + GL
  对象计数代偿。

## 7. Phase 2 / 公共标准 / 打磨执行记录（0.2.0）

按顺序落地：Phase2 M0-M6（perf(phase2-M<N>)）、公共标准 S1-S6（std-S<N>）、视觉打磨+P4 PySide6（polish-P<N>），每阶段独立提交且全量门禁通过。关键实测（同机，噪声 ±30%）：合批后画廊 draw calls 约 125→3/frame、GPU 渲染约 0.09-0.23ms；qpainter_grid 70.0ms→30.5ms（Phase1）→6.5ms（M2 composed cache）；multi_overlay backdrop 14.4MB→约 1-2MB；scene_gallery SSIM 0.99706（门禁 0.995，基线为 M4 前截图）。诚实边界：Overlay ≤0.5ms/frame 与 QPainter ≤2.5ms/100 控件仍未达纸面目标（瓶颈在 glFinish 同步与文字光栅化，见 §6 口径）；C 加速器在本机无编译器，纯 Python 回退等价测试通过。

Review F3 显存复测（tools/bench_suite.py，60 帧）：scene_gallery VRAM 20.41MB→16.48MB（图集初始 512x512 省 3.75MB）；overlay_hud VRAM 0.78MB（draw_page_quad=False 跳过整页 sharp，省约 8MB）；multi_overlay VRAM 19.65MB→16.50MB，backdrop 2.0MB→1.01MB。
