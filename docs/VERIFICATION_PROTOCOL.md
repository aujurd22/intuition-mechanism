# 验证协议（Verification protocol，自 P278 起强制）

> 这一节不是方法论修辞，是因为一次真实的翻车写下来的。

## 为什么有这条规则

P278 的 verdict 在提交（`00619fe`）之后被一个只读复核代理独立重写复算，抓出四个问题：

1. **复现闸门算出来却没有接线**——脚本算了 gate，然后照样给三条预测判分；
   `INCONCLUSIVE` 分支根本不存在，`declared_deviation` 里那句「已通过」还是硬编码字符串。
   复核者把输入扰动 +5 px 后用**同一份脚本**跑，它照样输出 MIXED、照样自称通过。
2. **机制结论依赖一个物理上不可能的样本**——Monopoly 的 `-18 px` 视差在正基线校正立体里不存在；
   剔掉它，木块的「离群」结论就没了（P-tmpl-1 因此从 PASS 降为 PARTIAL）。
3. **同义反复的对照被当成胜利**——Midd2 放不下任何模板，中位数≡中心模板，等于没做任何事，
   却计入了「12 条对照全通过」。
4. **措辞与数据不符**——「6 行没有 bbox」实为 5 行 + 1 行无 rel_err；「14×9」实为 112 次匹配；
   「约 2 px」实为平均 −1.3 px；「打到背景」是没测量过的说法。

四条的共性是同一个：**判据存在，但没有被强制**。所以规则不是「要更仔细」，而是**要能被机器拒绝**。

## 规则（P278 及以后）

一个实验只要提交了机读 verdict（`p<ID>_verdict.json`），就必须同时提交
`verifications/p<ID>.json`，包含三块：

```json
{
 "independent_recompute": {
   "script": "verify/p<ID>_indep.py",     // 不得 import 被测估计器
   "tolerance_px": 1.0, "observed_max_abs_px": 1.0, "status": "PASS"
 },
 "perturbation_test": {
   "script": "verify/p<ID>_perturb.py",   // 扰动输入，要求闸门真的开火
   "perturbation": "...", "expected": "...", "observed": "...", "status": "PASS"
 },
 "validity_clauses": ["...数据有效性条款，例如：负视差无效..."]
}
```

并且 verdict 里必须冻结 `prereg_sha256` 与 `raw_sha256`。

`verify_verdict.py` 会拒绝：

- 缺验证记录；记的是 PASS 但脚本不存在；
- `observed_max_abs_px > tolerance_px`；
- 冻结哈希与文件不再一致（有人事后改了预注册或原始数据）；
- 台账里没有对应的行，或行里没写出 verdict 的总体结论；
- `validity_clauses` 为空。

`ID < P278` 的历史行**豁免**（列为 grandfathered），因为把新纪律追溯适用会让 200 多行因与内容无关的理由失败。

## 怎么加一个新实验（模板）

```bash
# 1. 预注册（跑之前！）
#    p<ID>_preregistration.json  含 predictions / falsifies / validity_clauses
# 2. 跑         -> out/p<ID>/p<ID>_raw.json
# 3. 判定       -> p<ID>_verdict.json（含 hashes.prereg_sha256 / raw_sha256）
# 4. 独立复算   -> verify/p<ID>_indep.py        （重写估计器，不 import 被测代码）
# 5. 扰动测试   -> verify/p<ID>_perturb.py      （把闸门推到失败，确认它真的短路）
# 6. 记录       -> verifications/p<ID>.json
# 7. CI         -> python registry_check.py && python audit_provenance.py && python verify_verdict.py
```

## 数值拟合的自由度检查（2026-12-08 新增）

**规则**：一个拟合如果在 n 个采样点上确定 p 个参数、且 n = p，它就没有剩余自由度。
这种情况下残差按定义为零（到数值精度为止），所以：

- 判据（如 "c2 < 1e-12"）**不能**证明模型形式正确，只能说明"在这 n 个点上解出了这组系数"；
- 不能声称该展开或模型在**未参与拟合的区间**也成立；
- 判定结果对采样区间、精度和阶数高度敏感，而这三个量恰恰是设计者自己选的。

**必须做**（至少一项，最好三项）：

1. 增加独立采样点使 n > p，报告最小二乘残差与剩余自由度；
2. 改变拟合阶数 M，看被检系数是否稳定——若 M 变化导致判定翻转，原判定就是过拟合；
3. 改变精度与采样区间，看判定是否稳定。

**外部实例（2026-12-08 审查发现，非本仓库）**：
`PhoenixYin13/ramanujan-reverse-engineering` 的 cusp 过滤器中，`fit_cusp(M=7)` 用
9 个采样点解 9 个参数（w + c0..c7），`other_cusp` 用 10 个点解 10 个参数——两组都是
方阵插值，没有多余采样点做残差检验。它报告的 30/30 与 0 误接受**未必是错的**（PASS
与 FAIL 之间数值间隔很大），但该拟合本身不能证明渐近展开在拟合区间之外成立。这正是
本仓库 `P160` 固化 PSLQ 协议时要防的同类问题：**判据存在，但它没有自由度**。

**本仓库现状**：唯一显式的 n = p 拟合是 `experiments/p154_sequence_families.py` 的
`polyfit_continuation()`（n 个点拟合 n−1 次多项式），而它**是被故意用作过拟合对照**
（docstring: "the canonical OVERFIT continuation"）——这是该规则的正面用例，不是违规。
其余 `lstsq` / `polyfit` 调用（p13 / p14 / p15 系列 / p26b / p29 / p30 / p275 等）
**未逐个核查自由度**，列为待自查项；核查时必须报告设计矩阵的形状（采样点数 vs 列数）。

## 已做的破坏性验证（这两条测试本身要能失败）

| 破坏 | 期望 | 实测 |
|---|---|---|
| 移走 `verifications/p278.json` | 验证门失败 | `[FAIL] P278: no verification record`，exit 1 |
| 往 `p278_preregistration.json` 追加一个空格 | 冻结哈希失配 | `[FAIL] P278: frozen prereg_sha256 no longer matches`，exit 1 |
| 恢复后 | 通过 | `VERIFICATION GATE: PASS — 1 enforced row(s), 5 grandfathered` |

## 现状

- `verify/p278_indep.py`：独立 NCC 重实现，**125 个位置，max |diff| = 1 px**（容差 1 px；
  1 px 来自近似并列视差在浮点求和顺序上的翻转）。
- `verify/p278_perturb.py`：扰动 +5 px 后跑**真实的** `p278_analyze.py`，输出
  `INCONCLUSIVE` / 全部 `NOT SCORED` / 文本写明 FAILED。
- 复核代理的独立实现（同一批位置）给出 **0 px**——两份独立实现互相印证。
