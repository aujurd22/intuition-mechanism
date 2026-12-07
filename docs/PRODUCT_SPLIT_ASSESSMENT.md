# 产品线分仓评估（2026-12-08）

结论先行：**三个模块现在都不能干净拆出去。** 分仓的前提是先把跨模块依赖切断，而切断动作可以在本仓内完成；真正创建新仓库需要单独决定（仓库名、可见性、是否保留实验台账的历史）。

## 依赖现状

| 模块 | 体积 | 外部依赖 | 能否单独拆 |
|---|---|---|---|
| `intuition_pack/` | 177K，13 个 .py | 根目录 `llm_client`（112 行，纯标准库） | 改一行 import 即可 |
| `hallucination_gate/` | 89K，6 个 .py | **`intuition_pack.verifiers` / `intuition_pack.pack`** + `llm_client` | 不能，跨模块 |
| `fastuse/` | 108K | `playwright` + **根目录 `p282_fastuse`（264 行）/ `p289_borrowed`（111 行）/ `p290_spec`（299 行）** | 不能，依赖实验脚本 |

`fastuse/fastuse.py` 直接这样开头：

```python
from p282_fastuse import process, parse_state, do_action, gate, screenshot
from p289_borrowed import enforce_claims, validate_action, set_of_marks
from p290_spec import normalize_spec, evaluate, describe
```

也就是说，产品代码在 import 实验脚本。这在研究仓里合理（实验和产品同时演化），但作为独立仓库就断了。

## 解耦需要做的三件事

**1. 把 `llm_client` 变成共享包**（半小时）
`llm_client.py` 只有 112 行、纯标准库（`urllib`），抽成 `packages/llm_client/` 或直接在各仓内复制。两个 MCP 模块和实验脚本都用它，复制是成本最低的做法。

**2. 把 `p282_fastuse` 的机械核心搬进 `fastuse/`**（2-3 小时）
需要的五个函数：`process`、`parse_state`、`screenshot`、`do_action`、`gate`。搬进去后 `fastuse/` 不再依赖根目录。这一步顺带解决一个真问题：P282 的 13/13 是产品的地基，地基代码现在住在实验脚本里，两边会漂移。

**3. 把 `p289_borrowed` / `p290_spec` 的接口合并进 `fastuse/`**（2-3 小时）
`enforce_claims`、`validate_action`、`set_of_marks`、`normalize_spec`、`evaluate`、`describe` 六个函数，410 行。搬完 `fastuse/` 才真正自包含。

**4. `hallucination_gate` 对 `intuition_pack` 的依赖要么合并、要么提取**
它需要 `VERIFIERS` 和 `Pack`。两条路：
- 合并成单个仓（两个 MCP server 属于同一套"输出门控"资产）；
- 把 `verifiers.py`（10K）提成独立小包，两边都依赖它。

我建议合并——它们回答的是同一个问题（"这个主张能不能出厂"），拆开反而增加版本同步成本。

## 分仓的前置条件

解耦完成后，每个仓还需要：

- **README 只写这个仓做什么**，并明确它**不是**什么。`intuition_pack` 现在的定位过宽：`pack_build` 只是把人工提供的 charter、exemplars 和已注册验证器组织起来，不是"直觉发现引擎"。外部审计 2026-12-07 那条批评是对的。
- **一个 5 分钟能跑通的 demo**。现在三个模块都要先理解整套台账才能跑，这是 `28 star` 的直接原因。
- **LICENSE 与版本号**。本仓已加 MIT；分出去的仓各自要带。
- **测试**。`test_intuition_pack_e2e.py`（4.4K）、`test_intuition_pack_mcp.py`（2.1K）、`test_plugins_v3.py`（5.4K）现在在根目录，要跟着模块走。

## 顺序建议

1. 先做解耦（3 项 import 切断），**不创建新仓库**，只在当前仓内让 `fastuse/`、`intuition_pack/` 自包含。这一步收益立刻可见：产品代码不再依赖实验脚本，回归测试能单独跑。
2. 解耦完成后，`docs/` 里的定位说明改一遍（"判断知识蒸馏与部署框架"，不是"发现引擎"）。
3. 再决定分仓。分仓是外部动作（新仓库、可见性、是否带历史），需要单独确认；技术上此时已经是一个 `git subtree split` 的距离。

## 不做的事

- **不为了分仓去改实验脚本的接口**。`p282_fastuse.py` 是 P282 的工件，改它等于改证据；只把函数复制进 `fastuse/`，原件留在原位。
- **不在解耦时"顺便优化"**。这一步只做 import 搬家，任何行为改动都会让 P282/P285 的验证记录失去指向。
