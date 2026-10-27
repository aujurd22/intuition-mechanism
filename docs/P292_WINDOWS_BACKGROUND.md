# P292：Windows 后台操作（不抢鼠标）实测

**问题**：computer use 在 Windows 上默认用 SendInput/坐标点击，会霸占用户鼠标。
**答案**：分层，按"侵入性"从低到高排；T0 能满足的场景根本不碰鼠标。

| 层 | 机制 | 动鼠标？ | 抢焦点？ | 适用 |
|---|---|---|---|---|
| **T0** | UIA 模式（Invoke / Value / Toggle / Select / Scroll / Expand） | **否** | 可能，动作后自动恢复 | 标准控件（Win32/WinForms/WPF/UWP 大多可） |
| T1 | 后台窗口消息（PostMessage WM_*） | 否 | 否 | 老式 Win32；现代应用常忽略 |
| T2 | 物理输入（SendInput） | **是** | 是 | 无 UIA 模式的控件，兜底 |
| T3 | 独立会话 / VM / Windows Sandbox | 否（对用户） | 否 | canvas、游戏、远程桌面类应用 |

## 实测（`python p292_win_uia.py --selftest`，10/10 通过）

用 `tools/uia_fixture.ps1` 起一个真实 WinForms 窗口，在用户前台窗口是别的程序
（即目标窗口在后台）时执行动作：

| 检查 | 结果 |
|---|---|
| 按钮 Invoke 生效（后台，标签变 Done A） | PASS |
| Invoke 过程中光标位移 | **0 像素** |
| Invoke 后前台窗口恢复 | PASS（AttachThreadInput + ALT 解锁） |
| ValuePattern 写入文本框 | PASS，光标不动 |
| Toggle 复选框 | PASS，光标不动 |
| 用户活跃时（idle < 800ms）拒绝物理输入 | PASS |

结论：**标准控件可以做到"零鼠标占用"**；键盘焦点可能被短暂夺走，
我们实测并实现了"动作后恢复前台窗口"。

## 关键实现（`p292_win_uia.py`）

- `WinApp(title_re)`：按标题找顶层窗口；`snapshot()` 输出紧凑可操作元素清单
  （`[c3] Button "Set A"`、Edit 带 value、CheckBox 带 checked）。
- 动作：`invoke / set_value / toggle / select / expand / scroll`，每个动作返回
  `{ok, verified, pattern, cursor_moved, fg_changed_raw, fg_restored, ms, user_idle_ms}`。
- **物理输入守则**：`defer_physical(idle_ms)` —— 用户 800ms 内有输入就拒绝；
  强制时保存光标位置、点击、**立刻还原**。
- 之后可直接接 P290 的 spec 验收：动作后读控件值判定是否达成，而不是信模型自述。

## 做不到的与对策

- **无 UIA 模式的应用**（自绘 canvas、游戏、部分 Electron/Chromium）：
  Chromium 需启动 `--force-renderer-accessibility`；真无树的只能 T2/T3。
- **UWP 最小化后可能树不可用**：保持窗口不最小化，或走 T3。
- **真正零干扰的通用方案是 T3**：Windows 多会话（另一登录会话）或
  Windows Sandbox/VM —— 这是截图类 agent 唯一能做到"用户完全无感"的路。

## 建议的下一步

1. 把 T0 接进 FastUse 的处理器（`UIA 树 → 压缩状态`），替代坐标点击；
2. 对每个动作加 P290 spec（读回控件状态）——后台操作 + 机械验收天然互补；
3. T3 用一个 Windows Sandbox 跑截图模式做对照实验，量化"T0 覆盖率"。
