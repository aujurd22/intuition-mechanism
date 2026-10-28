# Computer-Use 横向对比（2026-10）

> 口径警告：不同基准不可直接相加。OSWorld 是全桌面任务（369 题），MiniWoB++ 是网页微任务（130 题）。
> 我们只在 MiniWoB 上有完整跑分，OSWorld 链路已通但尚未出分，因此**不做跨基准排名**。

## 1. OSWorld 系（全桌面，行业主榜）

| 系统 / 模型 | 基准 | 分数 | 来源 |
|---|---|---|---|
| Qwen3.8 Max | OSWorld-Verified (369) | **86.1%** | [benchlm OSWorld-Verified 榜](https://benchlm.ai/benchmarks/osworld-verified) |
| Claude Fable 5 | OSWorld-Verified | 85.0% | 同上 |
| Claude Mythos 5 | OSWorld-Verified | 85.0% | 同上 |
| StateAct + Claude Opus 4.8 | OSWorld 2.0 | **26.9%**（partial 61.6%） | [StateAct 论文](https://huggingface.co/papers/2607.22798) |
| Claude Opus 4.8（截图驱动） | OSWorld 2.0 | 20.6% | 同上 |
| Agent S2（Claude 3.7） | OSWorld（2024 版） | 34.5% | [arXiv 2506.16042](https://export.arxiv.org/pdf/2506.16042) |
| Claude 3.7 computer use | OSWorld（2024 版） | 28.0% | 同上 |
| **FastUse（我们）** | OSWorld | **未出分**（链路已通：VirtualBox + AT-SPI + pyautogui） | — |

## 2. MiniWoB++（网页微任务，我们主战场）

| 系统 | 任务集 | 分数 | 备注 |
|---|---|---|---|
| gpt-6 + 浏览器 MCP | 24 题子集 | 18/24 = **75%** | [DEV 对比文](https://dev.to/moe110/i-built-a-browser-for-ai-agents-then-benchmarked-it-against-playwright-mcp-and-browser-use-54od) |
| **FastUse（我们）** | 同 24 题子集 | 18/24 = **75%** | 级联 local→doubao-lite，平均 5.3s |
| **FastUse（我们）** | 全量 130 题 | 66/130 = **50.8%** | 全量含 28 个拖拽/绘制（我们 9/28）、6 个视觉计数（1/6） |

## 3. 速度与成本（我们的强项）

| 指标 | 截图循环类（行业常态） | FastUse 实测 |
|---|---|---|
| 每步模型输入 | ~1100 token（截图） | **10–46 token**（压缩状态/无障碍树） |
| 每任务耗时（24 题子集） | 40s+（公开数据） | **中位 1.4s，平均 5.3s** |
| 无效动作 | 无机械校验 | 每步声称核验，全量跑拦下 **42 次无效动作** |
| 桌面控制 | 接管鼠标/VM | Windows UIA **0 像素光标位移**，用户操作时自动让路 |

## 4. 我们与主流路线的差异

| 维度 | 主流 | FastUse |
|---|---|---|
| 感知 | 截图 + VLM | **无障碍树/DOM 压缩状态**（公开数据：同模型下 a11y 20.7% vs 截图 7.0%） |
| 完成判定 | 模型自报 / 末尾 LLM 裁判 | **子目标谓词机械验收**，自报 done 可被证伪 |
| 执行 | 坐标点击（占屏） | 三档：a11y 语义动作 → 坐标 → 物理输入（仅用户空闲时） |
| 失败恢复 | 重试/换模型 | 祖先级点击、鼠标序列、键盘、DOM 点击四重回退 + 遗留页识别 |

## 5. 已知短板（诚实）

1. **视觉语义**：拖拽/绘制 9/28、看图计数 1/6——没有视觉模型，这是硬缺口；
2. **多步表单**：邮件写信类流程（选中→工具栏→收件人联想→发送）未打通；
3. **OSWorld**：评测器覆盖不足，尚无分数；全量 369 预计单机 10–20 小时；
4. **果蝇式运动前端**：实测负收益（帧差 F1 0.947 vs EMD 0.142），已放弃该算法路线，只保留"帧差门控"作为可选信号。
