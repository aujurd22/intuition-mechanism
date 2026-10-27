# P291：MiniWoB++ 公开基准上的 FastUse 实测

**目的**：把 FastUse 从"自建测试站"搬到公开、可复现、带**页面自带奖励**的基准上，
让数字能与别的 agent 比较；并用失败分布决定架构改哪里。

- 基准：**MiniWoB++**（Liu et al. 2018；Farama `miniwob-plusplus`，130 个自包含
  HTML 任务，奖励由页面 JS 计算，无需人工标注）。
- 环境：本地 Chromium（Playwright），两种后端：
  - `--llm local`：本地 llama-server（Qwen2.5-7B-Instruct Q4）；
  - `--llm ark2`：云端 glm-5.3-flash（Ark plan 端点，key 走 `.env_plan`，不入库）。
- 子集：24 个 DOM 形态任务（`p291_miniwob.py:TASKS`），拖拽/画图/canvas 排除并单列。
- 复现：

```bash
git clone --depth 1 https://github.com/Farama-Foundation/miniwob-plusplus.git bench/miniwob-plusplus
python p291_miniwob.py --selftest                    # 环境自检（无 LLM）
python p291_miniwob.py --llm local --max-steps 8     # 本地 7B
python p291_miniwob.py --llm ark2  --max-steps 8     # 云端 glm-5.3
```

## 结果

### 优化过程（同一 24 任务、同一本地 7B）

| 版本 | 解出 | 成功率 | 平均轮数 | 平均耗时 |
|---|---|---|---|---|
| v0 初版（文本状态 + 纯 ref 点击） | 9/24 | 37.5% | 4.5 | 4.0s |
| v1 + 标签文本/链接识别/JSON 解析修复 | 11/24 | 45.8% | 3.5 | 2.6s |
| v2 + click_text / 类型矫正 / 失败提示 | **15/24** | **62.5%** | 3.7 | 3.3s |
| v3 + scroll/hover/容器匹配/原生点击 | **15/24** | **62.5%** | 4.1 | 4.2s |
| v3 + 云端 glm-5.3（同一 harness） | **18/24** | **75.0%** | 2.9 | 20.8s |

参考：公开博客在同一基准 24 任务上用 gpt-6 + 浏览器 MCP 得到 **18/24**。
**我们换模型后持平**；本地 7B 低 12.5 个百分点。

### 模型对照（关键结论）

| | 7B 本地 | glm-5.3 云端 |
|---|---|---|
| 解出 | 15/24 (62.5%) | 18/24 (75%) |
| 无效动作被拦下 | 43 | 4 |
| 平均轮数 | 4.1 | 2.9 |
| 单任务耗时 | 4.2s | 20.8s |

云端只多解了 3 个（checkboxes-soft/choose-date/find-word 一类需要算术、日期、精读），
**说明 harness 已经吃掉了大部分"简单任务"**；剩下 6 个（email×4、book-flight、click-menu）
**两种模型都挂**——这是观察层的问题，不是模型能力问题：

- email：正文只给 1800 字、元素只给前 120 个，邮件行是 `div.email-thread`
  这类容器，模型看到的是"文字墙"，没有"行 = 发件人+主题+正文"的结构；
- book-flight：价格表同理，需要按行对齐比较；
- click-menu：层级菜单需要 hover 展开，当前观察没有"展开后新增项"的层级信息。

## 每次提升来自哪里（ablation 摘要）

| 修复 | 影响的失败类型 |
|---|---|
| 观察项补 `label` 文本 + 去 HUD 噪声 | 复选框任务看不到选项名 |
| JSON 解析改 `raw_decode` | 模型输出两个对象导致 unparseable |
| 选择器加 `a`/`[role=link]`/`span[class*=link]` | click-link 观察为空 |
| `click_text`（按可见文字点，容器优先） | 链接/标签页/菜单项 |
| 原生 click 代替 set_checked | 页面校验依赖 click 事件，set_checked 不触发 |
| 观察分层：交互控件优先，容器类补 16 个 | 宽选择器挤占元素名额导致回归 |
| scroll/hover 动作 | 长列表、层级菜单 |
| 提交点按钮而非回车 | enter-text 误按 Enter |

## 结论（架构决策用）

1. **观察层是最大杠杆**：24 个任务里 5 个原本是"模型看不到"，补观察后 +6。
2. **验证层在挡错**：云端的 4 次、本地的 43 次无效动作被拦下——旧版本会当成功继续走。
3. **模型不是万能钥匙**：换强模型 +3，剩下的坑换模型也填不上（都挂在结构化读取）。
4. **下一步该做行级结构化观察**（表格行/邮件行/菜单层级 → 每行一条 state），
   预期 email×4 + book-flight + click-menu 里能再拿 3-5 个。

## 诚实边界

24 任务子集、单 seed、单次运行，无置信区间；MiniWoB 任务偏简单，不代表真实网页。
云端模型单任务 20.8s（含推理），本地 7B 4.2s——快是相对优势，但正确率低 12.5 点。
