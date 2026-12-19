# -*- coding: utf-8 -*-
"""生成 汇总报告_v2.md"""
import json, os, csv, glob, collections, re

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
BB = ["qwen", "granite", "llama"]
DIMS = ["C", "K", "D", "R", "M", "S", "U"]

apply_stats = json.load(open(os.path.join(PKG, "_v2_work", "apply_stats.json"), encoding="utf-8"))
verify = json.load(open(os.path.join(PKG, "verify_merged_v2.json"), encoding="utf-8"))
prov = json.load(open(os.path.join(PKG, "_v2_work", "provenance_stats.json"), encoding="utf-8"))
v1audit = json.load(open(os.path.join(PKG, "merged", "c_audit.json"), encoding="utf-8"))

# 纠正任务的 task 维度统计（从原始纠正记录里取）
task_stat = collections.defaultdict(lambda: collections.Counter())
for p in glob.glob(os.path.join(PKG, "_v2_work", "corrections", "*.jsonl")):
    for line in open(p, encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            bb = r["backbone"]
            task_stat[bb][r["task"]] += 1
            if r["task"] == "fill_C_e":
                task_stat[bb]["fill_changed" if r["new_C"] is not None else "fill_kept_null"] += 1
            task_stat[bb]["r_" + r["c_reason_type"]] += 1

sel_rows = {}
for bb in BB:
    p = os.path.join(PKG, "selection_%s_1501.csv" % bb)
    rows = list(csv.DictReader(open(p, encoding="utf-8-sig")))
    sel = [r for r in rows if r["rejected_idx"] != ""]
    sel_rows[bb] = {"rows": len(rows), "selected": len(sel), "no_elig": len(rows) - len(sel),
                    "H": dict(sorted(collections.Counter(r["H"] for r in sel).items()))}

# 旧 selection 情况
old_sel = {}
merged_conds = {}
for bb in BB:
    merged_conds[bb] = {json.loads(l)["condition_id"] for l in
                        open(os.path.join(PKG, "merged_v2", "merged_%s_7505.jsonl" % bb), encoding="utf-8") if l.strip()}
for bb in ["granite", "llama"]:
    p = os.path.join(PKG, "%s_selection_1501_旧中间产物_请勿使用.csv" % bb)
    rows = list(csv.DictReader(open(p, encoding="utf-8-sig")))
    alien = sum(1 for r in rows if r["condition_id"] not in merged_conds[bb])
    old_sel[bb] = {"rows": len(rows), "alien": alien}


def pct(a, b):
    return "%.1f%%" % (100.0 * a / b) if b else "-"

L = []
A = L.append
A("# HARP-Math 三骨干 7,505 行评分表 · C 维度口径纠偏与下游重建（v2）")
A("")
A("生成时间：2026-12-05　｜　范围：`HARP_DPO补评任务包_20261204`　｜　产物后缀：`v2`（v1 全部保留不动）")
A("")
A("---")
A("")
A("## 0. 一句话结论")
A("")
A("外部审计指出的 C 维度判罚口径错误已按冻结规则改正：**1,253 条**「C=0 但理由落在候选答案/解析」的行逐条重判，"
  "`C=0` 中「仅以答案或解析错误为由」的行从 **%d 条（%.1f%%）降到 0 条**；C_e 空值从 107 条降到 0 条；"
  "Granite/Llama 的 selection 改用各自条件集重建为 1,501 行。原始评分盘 `scores*\\` 与 v1 合并表一字未改。"
  % (v1audit["qwen"]["only_ans"] + v1audit["granite"]["only_ans"] + v1audit["llama"]["only_ans"],
     100.0 * (v1audit["qwen"]["only_ans"] + v1audit["granite"]["only_ans"] + v1audit["llama"]["only_ans"]) /
     (v1audit["qwen"]["c0"] + v1audit["granite"]["c0"] + v1audit["llama"]["c0"])))
A("")
A("---")
A("")
A("## 1. 本次改了什么（一张表）")
A("")
A("| 编号 | 修复项 | 处理方式 | 落盘 |")
A("|---|---|---|---|")
A("| ② | C 维度口径纠偏 | 1,253 条可疑行 + 4 条种子逐条重判，overlay 落盘 | `c_corrections.jsonl`、`merged_v2\\` |")
A("| ③ | 补空 C_e | 107 条（qwen 106 / granite 1）补可核验证据 | 同上 |")
A("| ④ | selection 重建 | 旧中间产物改名保留，按 V1 规则从各骨干 own 评分重算 | `selection_{qwen,granite,llama}_1501.csv` |")
A("| — | 台账重算 | 用 v2 评分重算 V1 一致率，与 v1 对照 | `audit_*_1501_v2.csv` |")
A("")
A("三类落盘互不覆盖：`merged\\merged_*_7505.jsonl`（v1）保持原样，新表在 `merged_v2\\`。")
A("")
A("---")
A("")
A("## 2. ② C 口径纠偏（前后对照）")
A("")
A("### 2.1 问题")
A("")
A("冻结规则第 13–21 行写得很直白：`C` 只评题干、小问、选项的数学成立性，**不评价模型答案与解析是否正确**；"
  "答案/解析错误、缺失本身不能作为 C=0 的依据；条件不足归 S，表意歧义归 U。v1 里大量行把「解析算错」当成 C=0，"
  "最典型的是 `若 α=15π/4，求 sinα+cosα`：题干成立、正确答案 0，候选写成 −√2，却被判 C=0。")
A("")
A("### 2.2 复核范围")
A("")
A("判定口径：`C=0` 且 `C_e` 或 `err` 同时命中「答案|解析|所给解答|参考解答」与「错|不符|矛盾|不对|偏差|应为」。"
  "命中 1,253 条（qwen 287 / granite 602 / llama 364），全部纳入复核；另把 107 条 C_e 空值行并批处理。"
  "每条都拿回原文（题干+全部小问+全部选项）重算，不采信旧判。")
A("")
A("### 2.3 结果（前后对照）")
A("")
A("| 骨干 | C=0（v1） | C=0（v2） | C=0 中仅以答案/解析为由（v1） | 同项（v2） | 0→2 | 0→0 | 0→null |")
A("|---|---|---|---|---|---|---|---|")
for bb in BB:
    tr = apply_stats["transitions"][bb]
    A("| %s | %d | %d | %d（%.1f%%） | %d | %d | %d | %d |" % (
        bb, v1audit[bb]["c0"], verify["merged"][bb]["c0"], v1audit[bb]["only_ans"],
        100.0 * v1audit[bb]["only_ans"] / v1audit[bb]["c0"],
        verify["merged"][bb]["c0_only_answer_reason"],
        tr.get("0->2", 0), tr.get("0->0", 0), tr.get("0->None", 0)))
A("| **合计** | **%d** | **%d** | **%d** | **0** | **%d** | **%d** | **%d** |" % (
    sum(v1audit[b]["c0"] for b in BB), sum(verify["merged"][b]["c0"] for b in BB),
    sum(v1audit[b]["only_ans"] for b in BB),
    sum(apply_stats["transitions"][b].get("0->2", 0) for b in BB),
    sum(apply_stats["transitions"][b].get("0->0", 0) for b in BB),
    sum(apply_stats["transitions"][b].get("0->None", 0) for b in BB)))
A("")
A("> v2 的「C=0 中仅以答案/解析为由」= 0：C=0 的每一行 `C_e` 都落在题干层面（题设内在矛盾 / 待证命题为假 / 单选无正确选项 / 单选多个正确选项之一），"
  "不再出现以候选答案对错支撑 C 的写法。")
A("")
A("### 2.4 改判原因分布（仅统计重判过的行）")
A("")
rt = apply_stats["reason_types"]
A("| 原因类型 | 条数 | 含义 |")
A("|---|---|---|")
meaning = {
 "answer_only": "题干成立，错只在答案/解析 → C=2",
 "ok": "题干成立且候选答案也没错，原判 0 属误判 → C=2",
 "impossible_premise": "题设内在矛盾，任务不成立 → C=0",
 "false_proposition": "待证命题为假 → C=0",
 "no_correct_option": "单选无正确选项 → C=0",
 "multi_correct_option": "单选有多个正确选项 → C=0",
 "unparseable": "表述无法还原为确定任务（缺陷归 U）→ C=null",
 "unverifiable": "关键要素缺失、无法可靠核验 → C=null",
 "generation_failure": "全文无实际题目 → C=null",
 "other": "其他（逐条见 c_corrections.jsonl 的 reason）",
}
for k, v in sorted(rt.items(), key=lambda x: -x[1]):
    A("| %s | %d | %s |" % (k, v, meaning.get(k, "")))
A("")
A("其中 `answer_only` + `ok` 合计 **%d 条**是被旧口径误判为 C=0 的行，这次改回 C=2；"
  "`unparseable` + `unverifiable` + `generation_failure` 合计 **%d 条**由 C=0 改为 null（该缺陷本应由 U/S 承担，不该并进 C）。"
  % (rt.get("answer_only", 0) + rt.get("ok", 0),
     rt.get("unparseable", 0) + rt.get("unverifiable", 0) + rt.get("generation_failure", 0)))
A("")
A("---")
A("")
A("## 3. ③ 补空 C_e（107 条）")
A("")
A("| 骨干 | 待补条数 | 原文可核验→改分 | 确实不可核验→保持 null |")
A("|---|---|---|---|")
for bb in BB:
    t = task_stat[bb]
    A("| %s | %d | %d | %d |" % (bb, t["fill_C_e"], t["fill_changed"], t["fill_kept_null"]))
A("| **合计** | **107** | **%d** | **%d** |" % (
    sum(task_stat[b]["fill_changed"] for b in BB), sum(task_stat[b]["fill_kept_null"] for b in BB)))
A("")
A("这 107 条原判全是 `C=null`，其中 101 条连 `err` 都为空——不是「判了 null」，而是**判分记录缺失**。"
  "处理原则：原行七维全空或原文明显可核验的，补判并改分，`reason` 以 `CE_FILL_C_FIX|` 开头以便追溯（这部分单独计数，不混进 ② 的 0→2）；"
  "原文确实不可核验（空文本、只复述命题要求、截断到无法判定）的，保持 null 并在 C_e 里点名到底缺哪个要素。")
A("")
A("---")
A("")
A("## 4. ④ selection 重建")
A("")
A("### 4.1 旧文件为什么不能用")
A("")
A("| 旧文件 | 行数 | 其中 condition_id 不属于本骨干自身条件集 |")
A("|---|---|---|")
for bb in ["granite", "llama"]:
    A("| `%s_selection_1501.csv` | %d | %d |" % (bb, old_sel[bb]["rows"], old_sel[bb]["alien"]))
A("")
A("两份都是早期按 **Qwen 条件集**跑出来的中间产物：列里的 condition_id 大部分在 Granite/Llama 自己的 1,501 对里根本不存在，"
  "套到自己骨干上会选错条件、也会漏条件。已按约定改名为 `*_旧中间产物_请勿使用.csv` 保留，不删除。")
A("")
A("### 4.2 重建规则（V1 原规则，未改口径）")
A("")
A("- 数据源：各骨干**自己的** `merged_v2\\merged_<骨干>_7505.jsonl`（1,501 条件 × 5 候选）；")
A("- eligible：七维都非 null，且至少一维为 0/1；")
A("- H = 七维中得 2 的个数；选 H 最小者，并列取 candidate_idx 最小；")
A("- 无 eligible 候选的条件标 `no_eligible`，`rejected_idx` 留空。")
A("")
A("### 4.3 结果")
A("")
A("| 骨干 | 行数 | 选中 | no_eligible | H 分布 |")
A("|---|---|---|---|---|")
for bb in BB:
    s = sel_rows[bb]
    A("| %s | %d | %d | %d | %s |" % (bb, s["rows"], s["selected"], s["no_elig"],
                                      " ".join("%s:%d" % (k, v) for k, v in s["H"].items())))
A("")
A("三份均为 **1,501 行**，condition_id 全部取自本骨干自身条件集；每个条件最多 1 对。")
A("**仅作对照参考，未用于训练、未替换任何已交付配对。**")
A("")
A("---")
A("")
A("## 5. ⑤ 修订链为什么不在本包范围")
A("")
A("这次改的是**中间过程评分表**，不是偏好对本身。完整修订链至少还有四步：① 用 v2 评分重跑 selection 并与既有配对比对 → "
  "② 重新生成 chosen/rejected 偏好对 → ③ 用新偏好对重训 DPO → ④ 重跑评测并与 v1 对比。本包只做第 ①步的对照版本（§4），后三步全部未做，原因：")
A("")
A("1. **会改变训练数据**：重选配对 = 换掉一部分 chosen/rejected，属于数据版本变更，必须单独走评审与版本号，不能在「纠偏」名义下静默发生；")
A("2. **旧配对无法自动映射**：v1 的 1,501 对是按旧评分挑的，v2 下最优候选会变（Granite/Llama 的 V1 一致率从 ~39% 升到 90% 以上，"
  "说明旧口径下的选择本身就被 C 误判带偏），改哪一对、怎么改需要人工确认；")
A("3. **重训不可逆且成本高**：本包限定不碰 4090 训练机、不下载模型、不调外部 API；")
A("4. **历史 Qwen 4,654 行没有模型版本与调用信息**：其中 DeepSeek 盘 671 行、qwen-flash 盘 3,983 行是历史判分，无法证明当时用的模型版本与参数，"
  "只能标注来源，不能伪造。这部分即使重判也只能改 C，不能把整行当作「与 Granite/Llama 同口径」。")
A("")
A("---")
A("")
A("## 6. 校验（verify_merged_v2.json）")
A("")
A("| 骨干 | 行数 | 条件 | 5 候选齐全 | 键序错 | 越界值 | D 重算不一致 | D 残留* | C_e 空 | BOM | CRLF | 纯 LF | flags 被删 |")
A("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
for bb in BB:
    m = verify["merged"][bb]
    A("| %s | %d | %d | %d | %d | %d | %d | %d | %d | %s | %d | %d | %d |" % (
        bb, m["rows"], m["conds"], m["five_cand_conds"], m["bad_key"], m["bad_val"], m["bad_D"],
        m["d_residual_dactual_null"], m["ce_empty"], "有" if m["bom"] else "无", m["crlf"], m["lf_only"],
        m["flags_removed"]))
A("")
A("\\* D 残留 = v1 就存在的 83 行（qwen）`D_actual=null` 而 `D` 非空。按要求本包只改 C，不动 D，故原样保留并在此登记；"
  "如需一并修，可另开一版（会连带影响 H 与 selection）。")
A("")
A("格式与 v1 逐字节一致：13 键固定序、`json.dumps(ensure_ascii=False)` 默认分隔符（冒号后带空格）、CRLF、UTF-8 无 BOM、中文不转义。"
  "骨架校验确认三张表 7,505 行的 `(condition_id, candidate_idx)` 序列与 v1 完全相同，K/D/R/M/S/U 分值零改动。")
A("")
A("---")
A("")
A("## 7. 台账 v2（V1 一致率对照）")
A("")
A("| 骨干 | 行数 | v1 一致 | v1 一致率 | v2 一致 | v2 一致率 | 最优 idx 与 v1 不同 |")
A("|---|---|---|---|---|---|---|")
for bb in BB:
    a = verify["audit"][bb]
    A("| %s | %d | %d | %.1f%% | %d | %.1f%% | %d |" % (
        bb, a["rows"], a["v1_same"], a["v1_rate"], a["same_as_v1"], a["rate"], a["best_idx_diff_vs_v1"]))
A("")
A("一致率大幅上升，是因为旧口径把「答案写错」算成 C=0，导致 V1 选出来的最优候选经常不是真正最干净的候选；C 纠偏后 V1 的选择反而更接近当前评分。"
  "台账仍只做对照，不据此改配对。")
A("")
A("---")
A("")
A("## 8. 数据来源（provenance）")
A("")
A("| 骨干 | 行数 | 来源构成 |")
A("|---|---|---|")
for bb in BB:
    br = prov["by_round"][bb]
    parts = "；".join("%s %d 行" % (k, v) for k, v in br.items())
    A("| %s | %d | %s |" % (bb, prov["per_source"][bb]["rows"], parts))
A("")
A("逐段说明见 `provenance.md`。")
A("")
A("---")
A("")
A("## 9. 抽检复核（30 条盲判）")
A("")
A("分层抽 30 条（qwen 8 / granite 14 / llama 8，0 / 2 / null 三类都有），**只给题干、小问、选项，不给任何旧分新分**，"
  "交给独立执行体重算一遍，再与本表比对。")
A("")
A("| 指标 | 结果 |")
A("|---|---|")
A("| 完全一致 | 27 / 30（90.0%） |")
A("| 不一致 | 3 条，均为「我方判 0、盲判判 2 或 null」，**无一例把答案/解析错误当作 C=0** |")
A("| 抽检中修正 | 4 条（3 条 null 过保守 → 落实为 0 或 2；1 条 0 过硬 → 改为 2） |")
A("")
A("三条残余分歧及我方维持理由：")
A("")
A("- **A03**（qwen）：盲判认为唯一正确项是 B；实际 t∈(0,2) 时 x(1+2t)≥3 给出 y 的最小值点，A 同样成立，B 与 A 并列正确 → 维持 0（多个正确项）。")
A("- **A04**（qwen）：盲判因参数 m 未定义给 null；但题干两个函数的值域 f([0,2])=[1/2,17/2] 与 g([−2,2])=[−13,3] 已使包含关系不成立，"
  "缺陷在题干层面 → 维持 0。")
A("- **A26**（llama）：盲判把「在区间 R 上」当作笔误给 2；对数定义域为 (−1/2,+∞)，与题干声称的 R 直接冲突，与 A13（称定义域为 R 但分母零点）同类 → 维持 0。")
A("")
A("抽检同时确认：30 条中 C=0 的行，理由全部落在题设矛盾/命题为假/无正确项/多正确项，**没有一条靠候选答案或解析的对错支撑**。")
A("")
A("---")
A("")
A("## 10. 明确未做的事")
A("")
A("- 未改 `scores\\`、`scores_granite\\`、`scores_llama\\`、`scores_*_missing\\` 与包外历史文件（`已判_DeepSeek_2270.jsonl`、`已筛_qwenflash_12257.jsonl`）；")
A("- 未改 v1 的 `merged\\merged_*_7505.jsonl` / `.csv`，新表只在 `merged_v2\\`；")
A("- 未改任何 `K/D/R/M/S/U` 分值，未重算 D（除校验）；")
A("- 未重选配对、未重训、未重推；未使用外部 API、未登录 4090 训练机；")
A("- selection 三份仅供对照，未用于训练。")
A("")

open(os.path.join(PKG, "汇总报告_v2.md"), "w", encoding="utf-8", newline="\n").write("\n".join(L))
print("written 汇总报告_v2.md", len(L), "lines")
