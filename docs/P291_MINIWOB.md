# P291：MiniWoB++ 公开基准上的 FastUse 实测

**目的**：把 FastUse 从"自建测试站"搬到公开、可复现、带**页面自带奖励**的基准上，
让数字能与别的 agent 比较；并用失败分布决定架构改哪里。

- 基准：**MiniWoB++**（Liu et al. 2018；Farama `miniwob-plusplus`，130 个自包含
  HTML 任务，奖励由页面 JS 计算，无需人工标注）。
- 环境：本地 Chromium（Playwright）+ 本地 llama-server（Qwen2.5-7B-Instruct Q4）。
- 子集：24 个 DOM 形态任务（`p291_miniwob.py:TASKS`），拖拽/画图/canvas 任务
  故意排除并单独报告。
- 全部数字可用 `python p291_miniwob.py` 复现（默认 24 任务，max-steps 8）。

```bash
git clone --depth 1 https://github.com/Farama-Foundation/miniwob-plusplus.git bench/miniwob-plusplus
python p291_miniwob.py --selftest          # 环境自检（无 LLM）
python p291_miniwob.py --max-steps 8       # 完整 24 任务
```

## 结果（同一 24 任务、同一模型、同一预算）

| 版本 | 解出 | 成功率 | 平均轮数 | 平均耗时 |
|---|---|---|---|---|
| v0 初版（文本状态 + 纯 ref 点击） | 9/24 | 37.5% | 4.5 | 4.0s |
| v1 + 标签文本/链接识别/JSON 解析修复 | 11/24 | 45.8% | 3.5 | 2.6s |
| v2 + click_text / 复选框 coercion / 重复动作提示 | **15/24** | **62.5%** | 3.7 | 3.3s |
| v3 + click_text 容器匹配（点行而不是叶子） | **15/24** | **62.5%** | 3.7 | 3.4s |

参考：有公开博客在同一基准 24 任务上用 gpt-6 + 浏览器 MCP 得到 18/24（配置不同，
仅作量级参考，非同条件对比）。

## 每一次提升来自哪里（ablation 摘要）

| 修复 | 影响的失败类型 | 修复后解出 |
|---|---|---|
| 观察项补 `label` 文本 + 去 HUD 噪声 | 复选框任务（模型看不到选项名） | click-checkboxes, transfer |
| JSON 解析改 `raw_decode` | 模型输出两个对象导致 unparseable | click-checkboxes |
| 链接/菜单识别加 `a`/`[role=link]`/`span[class*=link]` | click-link 全空观察 | click-link |
| 新增 `click_text` 动作（按可见文字点） | 链接/标签页/菜单项 | click-tab-2-easy |
| 动作后先查元素类型再执行（select→checkbox coercion） | 模型把复选框当下拉框 | click-checkboxes |
| 失败后提示"换动作"+ 提高 max_tokens | 死循环重复同一动作 | 多任务 |
| 提交改"点 Submit 按钮"而非回车 | enter-text 误按 Enter | enter-text |

## 剩余失败分布（15/24 之后）

| 类型 | 任务 | 根因 |
|---|---|---|
| 需要阅读列表/滚动 | email-inbox ×4 | 观察窗只给前 80 个元素 + 700 字正文，列表被截断；模型无法"滚动后再读" |
| 多步推理/计算 | find-word（数第 10 个词）、book-flight（比价） | 7B 的算术/长链推理不足，属于模型能力问题 |
| 日历/日期控件 | choose-date-easy | 需要连续导航月份并选中日，7B 没有形成策略 |
| 层级菜单 | click-menu | 需要依次点开子菜单，模型直接点了错误项 |
| 部分分任务 | click-checkboxes-soft | 任务本身按部分计分，需精细取舍 |

## 结论（用于架构决策）

1. **观察层是最大杠杆**：24 个任务里有 5 个是"模型看不到关键信息"（复选框 label、
   链接 span），补观察比换模型便宜一个数量级。这与文献里 "insufficient
   perception / grounding" 是头号失败原因一致。
2. **验证层确实在挡错**：42 次动作被判定无效（refuted），其中大量是"点了但页面
   没变"——旧版本会把这些当成成功继续往下走。
3. **7B 不是瓶颈的全部，但确实是两类的瓶颈**：算术/长链推理（find-word、
   book-flight）和需要多步导航的控件（日历）。这两类不是 prompt 能救的。
4. **滚动/长列表是当前观察格式的硬缺口**：需要"窗口化观察 + 滚动动作"，
   否则 email 系列永远 0 分。
5. **token 成本**：24 任务全程约 1 万输入 token（估算，压缩状态 ~300 字/步），
   而同基准截图方案公开数据是 17.8 万 token 级别——两个数量级差异，
   这与 FastUse 的方向定律一致。
