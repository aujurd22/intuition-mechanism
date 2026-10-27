# FastUse — 果蝇式快计算机操作（P281-P283 架构生产实现）

**一条命令**：`python fastuse.py <url> "<自然语言目标>"` —— 自动规划、执行、验证网页操作。

## 架构（P281 设计的生产实现）

```
慢规划器（本地 7B）：自然语言目标 → 子目标序列（每个子目标带机械可判定的 done_when 谓词）
执行层：
  反射档（0 LLM）：唯一空输入框 + 目标点名值 → 直接填（DOM 值回读自检）
  决策档（本地 7B）：压缩状态 → 动作 JSON 批量（带预测声称）
收费站（机械）：每步预测声称 vs DOM 真值逐字核验，REFUTED 计数入审计
验收层（P290）：子目标完成 = 谓词成立（value/checked/visible/url/count/text/all），
  执行模型自报的 done 一律不信，谓词不成立即 REFUTED 并重试
```

## 实测指标（本地基准，P282/P285）

| 维度 | 截图循环（商业现状） | FastUse 实测 |
|---|---|---|
| 每步输入 | ~1100 token（截图） | **10-46 token（压缩状态）= 20-50 倍降** |
| 每步可验证性 | 无 | 预测声称机械核验（P270 循环） |
| 子目标完成判定 | 无（或模型自报） | **谓词规格机械判定，自报 done 可被 REFUTED**（P290） |
| 机械步延迟 | 秒-分钟 | **~260ms** |
| 端到端 | — | 登录→复选框→表单→报表 13 步全通（机械管线） |
| LLM 决策档 | — | 功能性运行，编排打磨中（见限制） |

## 用法

```bash
# 前置：本地 llama-server（端口 8499）加载 Qwen2.5-7B-Instruct Q4_K_M
python fastuse.py --local-site "在测试站完成任务：登录 admin/admin123，勾选 alpha 和 delta，提交"
python fastuse.py https://example.com "找到并点击第一个链接" --budget 30

# 只验证一个完成谓词（不需要 LLM，可用于调试/CI/回归）
python fastuse.py --check-spec '{"kind":"value","selector":"#username","equals":"admin"}' --local-site
python fastuse.py --check-spec '{"kind":"text","text":"欢迎回来"}' --local-site
```

- `--budget N`：最大动作步数（默认 60）
- `--report f.json`：结构化报告（步骤/声称精度/错误）
- `--screenshot-mode`：截图配对模式（对比实验用）

## 已验证的定律锚点

- 方向定律（P266）：压缩状态=方向信号，截图=量（20-50 倍 token 差实测）
- P270 坐标系教训：处理器直接给元素坐标（UIA/DOM），错位类错误被架构消灭
- P240 证据阶梯：压缩的带标签状态=可迁移证据层
- G6 边界：决策 LLM 对未见 UI 范式不会自发泛化——上报慢规划器是正解

## 诚实限制（当前版本）

1. **谓词质量取决于规划模型**：done_when 现在要求输出 JSON 谓词（P290），
   7B 偶尔给不出合法谓词 → 记 spec_missing 并降级为不可验证（fail-closed，
   不会假阳性）；谓词写得太弱（如页面上本来就有的文字）会提前收敛，
   仍需 `--check-spec` 预检或更强的"开工前不成立"约束；
2. **覆盖**：DOM 可访问性好的站点（表单/按钮/链接）效果最好；canvas/
   自绘界面退化为 OCR 兜底（未实现）；谓词依赖稳定 CSS/id，混淆类名的
   站点需退化到 text/url 谓词；
3. **决策模型**：本地 7B 对复杂多步推理有限——更强模型（云端）可插拔
   （llm_url 参数），但需要订阅/key；
4. **蒸馏路线**：操作记录（fastuse_audit.jsonl + p282_distill.jsonl）持续
   累积，为未来本地小模型蒸馏储备示范数据。

## 文件

- `fastuse.py`：产品主程序（本文件目录）
- `../p290_spec.py`：完成谓词语言 + 求值器（fail-closed）+ 25 条自测
- `../p290_spec_e2e.py`：真实页面上的谓词回归（密文/复选框/URL/计数）
- `../p290_loop_test.py`：无 LLM 的脚本化执行器，验证"自报 done 会被 REFUTED"
- `p282_fastuse.py`：处理器/动作层（被 fastuse.py 复用）
- `p282_testsite/index.html`：确定性基准站（四关卡）
- `p282_mech.py` + `p282_mech_final.json`：机械管线验证（13/13 全通）
- `fastuse_audit.jsonl`：操作审计日志（追加式）
