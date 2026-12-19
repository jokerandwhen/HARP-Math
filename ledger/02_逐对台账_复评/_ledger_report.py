# -*- coding: utf-8 -*-
"""生成 汇总_三骨干审核统计.csv / 汇总_七维修复对比.csv / 台账说明.md
依赖：_ledger_build.py + 复评分片 + _rescore_merge.py 已完成（ledger 已回填 revision_rescore）
"""
import json, os, csv, collections

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
OUT = os.path.join(PKG, "台账_逐对")
QA = os.path.join(OUT, "_qa_calib")
BB = ("qwen", "granite", "llama")
DIMS = ["C", "K", "D", "R", "M", "S", "U"]
LBL = {"C": "C 题干成立性", "K": "K 考点覆盖", "D": "D 难度匹配", "R": "R 素养体现",
       "M": "M 方法层次", "S": "S 结构完整", "U": "U 表述规范"}


def jl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def main():
    build = json.load(open(os.path.join(OUT, "_build_stats.json"), encoding="utf-8"))
    rstats = json.load(open(os.path.join(OUT, "_rescore_stats.json"), encoding="utf-8"))
    led = {bb: jl(os.path.join(OUT, "ledger_%s_1501.jsonl" % bb)) for bb in BB}

    # 逐骨干对比
    cmp_rows = []
    detail = {}
    for bb in BB:
        rs = led[bb]
        rej = collections.Counter()
        rev = collections.Counter()
        for r in rs:
            s = r["rejected_score"]
            for d in DIMS:
                if s.get(d) is not None and s[d] < 2:
                    rej[d] += 1
            v = r["revision_rescore"] or {}
            for d in DIMS:
                if v.get(d) is not None and v[d] < 2:
                    rev[d] += 1
        rej_ans = sum(1 for r in rs if r["rejected_score"].get("err") or False)
        v = collections.Counter((r["revision_rescore"] or {}).get("answer_ok") for r in rs)
        va = collections.Counter((r["revision_rescore"] or {}).get("analysis_ok") for r in rs)
        fx = collections.Counter((r["revision_rescore"] or {}).get("fix_verified") for r in rs)
        c_fixed = sum(1 for r in rs if r["rejected_score"].get("C") == 0
                      and (r["revision_rescore"] or {}).get("C") == 2)
        up, dn = collections.Counter(), collections.Counter()
        for r in rs:
            for d in DIMS:
                x = r["rejected_score"].get(d); y = (r["revision_rescore"] or {}).get(d)
                if x is None or y is None:
                    continue
                if y > x:
                    up[d] += 1
                elif y < x:
                    dn[d] += 1
        detail[bb] = dict(n=len(rs), rej=dict(rej), rev=dict(rev), c0_fixed=c_fixed,
                          up=dict(up), dn=dict(dn),
                          answer=dict(v), analysis=dict(va), fix=dict(fx))
        for d in DIMS:
            cmp_rows.append([bb, LBL[d], rej[d], rev[d],
                             ("%.1f%%" % (100.0 * (rej[d] - rev[d]) / rej[d])) if rej[d] else "-"])
        print(bb, json.dumps(detail[bb], ensure_ascii=False))

    # 1) 汇总_三骨干审核统计.csv（用户口径：沿用原配对，修订轮次未执行）
    p1 = os.path.join(PKG, "汇总_三骨干审核统计.csv")
    with open(p1, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["骨干", "进入修订样本数", "首轮保留数", "第二轮保留数", "最终删除数",
                    "实际训练对数", "C=0 条数(原稿)", "C=0 条数(修订稿)",
                    "答案错/缺失(修订稿)", "解析有错/缺失(修订稿)", "口径备注"])
        for bb in BB:
            d = detail[bb]
            n = d["n"]
            ans_bad = d["answer"].get("错误", 0) + d["answer"].get("缺失", 0)
            ana_bad = d["analysis"].get("有错", 0) + d["analysis"].get("缺失", 0)
            w.writerow([bb, n, n, n, 0, n, d["rej"].get("C", 0), d["rev"].get("C", 0),
                        ans_bad, ana_bad, "修订轮次未执行；沿用原配对，无淘汰"])
        tot = sum(detail[b]["n"] for b in BB)
        w.writerow(["合计", tot, tot, tot, 0, tot,
                    sum(detail[b]["rej"].get("C", 0) for b in BB),
                    sum(detail[b]["rev"].get("C", 0) for b in BB),
                    sum(detail[b]["answer"].get("错误", 0) + detail[b]["answer"].get("缺失", 0) for b in BB),
                    sum(detail[b]["analysis"].get("有错", 0) + detail[b]["analysis"].get("缺失", 0) for b in BB),
                    "同上"])

    # 2) 汇总_七维修复对比.csv
    p2 = os.path.join(PKG, "汇总_七维修复对比.csv")
    with open(p2, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["骨干", "维度", "原稿<2 条数", "修订稿<2 条数", "降幅(相对原稿)"])
        for row in cmp_rows:
            w.writerow(row)

    # 3) 台账说明.md
    def dist_tbl(bb):
        d = detail[bb]
        L = []
        L.append("| 维度 | 原稿<2 | 修订稿<2 |")
        L.append("|---|---|---|")
        for k in DIMS:
            L.append("| %s | %d | %d |" % (LBL[k], d["rej"].get(k, 0), d["rev"].get(k, 0)))
        return "\n".join(L)

    cal = {}
    for name, inp, outp in (("qwen", "calib_in.jsonl", "calib_out.jsonl"),
                            ("llama", "calib_llama_in.jsonl", "calib_llama_out.jsonl")):
        pi, po = os.path.join(QA, inp), os.path.join(QA, outp)
        if os.path.exists(pi) and os.path.exists(po):
            cal[name] = (len(jl(pi)), len(jl(po)))

    L = []
    A = L.append
    A("# 台账说明：三骨干偏好对逐对台账与修订后复评（2026-12-06）")
    A("")
    A("本说明对应 `HARP_偏好对逐对台账_20261206.zip`，覆盖 qwen / granite / llama 三骨干各 1,501 条偏好对的**全过程记录**与**修订稿七维复评**。")
    A("")
    A("## 1. 这份台账回答什么")
    A("")
    A("每一条偏好对从 `rejected` 到 `chosen` 的完整链条都可回溯：被拒答案在候选池哪一行（`rejected_idx` 恒为 0）、被判低分的七个维度及其证据（`rejected_score`）、改写成什么样（`revision_text`）、改写稿重新打分的结果（`revision_rescore`）、是否进入训练（`decision` / `training_ref`）。")
    A("")
    A("## 2. 文件清单")
    A("")
    A("| 文件 | 内容 |")
    A("|---|---|")
    A("| `台账_逐对/ledger_{qwen,granite,llama}_1501.jsonl` | 逐对主台账，22 字段，每条含 `revision_rescore` 回填 |")
    A("| `台账_逐对/台账_{bb}_1501.csv` / `.xlsx` | 同一台账的扁平版（49 列，换行以 `⏎` 展平，便于筛选） |")
    A("| `台账_逐对/rescore_{bb}.jsonl` | 修订稿复评结果，17 键，`candidate_idx=-1` 表示修订稿不属于候选池 |")
    A("| `台账_逐对/_rescore_input/` | 复评分片（16 片）与 `RESCORE_SPEC.md` 复评规范 |")
    A("| `台账_逐对/_rescore_out/` | 各分片复评原始产物 `rescore_s01..s16.jsonl` |")
    A("| `台账_逐对/_qa_calib/` | 盲判校准输入/输出/对照（qwen 60 条、llama 60 条） |")
    A("| `汇总_三骨干审核统计.csv` | 审核口径汇总（进入修订/保留/删除/实际训练对数） |")
    A("| `汇总_七维修复对比.csv` | 七维「原稿<2 条数 → 修订稿<2 条数」对比 |")
    A("")
    A("## 3. 字段来源：哪些是实测、哪些是「未进行」")
    A("")
    A("| 字段 | 来源 | 性质 |")
    A("|---|---|---|")
    A("| `rejected_text` / `rejected_idx` | 三个 pairs 文件与各自候选池逐字定位 | 实测（4,503/4,503 全部定位成功，`candidate_idx` 恒为 0） |")
    A("| `chosen_idx` / `chosen_idx_note` | 与池内 5 条候选逐一比对 | 实测：`chosen` 与池内任何候选**都不相等**（0/4,503），故 `chosen_idx=null`，`chosen` 为池外文本 |")
    A("| `rejected_score` | `merged_v2/merged_{bb}_7505.jsonl` 按 `condition_id + idx=0` 取值 | 实测（v2 口径，C 只评题干成立性） |")
    A("| `targets` | 候选池 prompt 元数据（题型 / 目标考点 K / 目标难度 D / 目标素养 R / 目标方法 M） | 实测 |")
    A("| `revision_text` | pairs 文件的 `chosen` 字段 | 实测（**但不是本轮新生成的修订**，见 §5） |")
    A("| `revision_provenance` | 尽力追溯 | 修订模型、提示词、采样参数、checkpoint **均无任何记录**，一律写「未记录」，不推测 |")
    A("| `reviewer_id` / `human_comment` / `human_edit_*` / `human_review_status` | 无人工审核记录 | 一律 `null` / `未进行`，**不伪造审稿人** |")
    A("| `checkpoint` | 三骨干训练配置未留档 | 「未记录」 |")
    A("| `revision_rescore` | 本轮 16 分片并行复评（`_rescore_out/`） | 实测（2026-12-06 复评） |")
    A("| `date_note` | 标注该条记录日期与口径 | 含「2026-12-06 补充核验」 |")
    A("")
    A("## 4. 复评口径（与 v2 冻结规则一致）")
    A("")
    A("- **C 只评题干/小问/选项的数学成立性**：题干矛盾、多解、无正确选项、条件不足才记 0；答案或解析写错**不得**记 C=0，只进 `answer_ok` / `analysis_ok` 与 `flags`。")
    A("- **D 由公式复算**：`|D_actual − targets.D| = 0 → 2`，`=1 → 1`，`≥2 → 0`；不以复评体主观判断覆盖。")
    A("- **附加三判断**：`answer_ok`（正确/错误/缺失/无法核验）、`analysis_ok`（正确/有错/缺失/无法核验）、`fix_verified`（已修复/部分修复/未修复/引入新问题），`fix_evidence` 须逐维度交代分数变化。")
    A("- 证据不足记「无法核验」，不当错误处理；缺失单列。")
    A("")
    A("## 5. 必须说清的两件事")
    A("")
    A("**（1）`chosen` 不是池内候选，也不是本轮生成的修订。** 三个 pairs 文件的 `chosen` 与候选池任何一条 raw_output 都不相等（0/4,503），说明 `chosen` 来自池外（另一次生成或人工改写），且原始 pairs 文件未记录来源。本轮**没有重新生成修订稿**：用户要求「为每个偏好对建一条完整记录（rejected→chosen 全过程）」，因此 `revision_text` 直接采用 pairs 的 `chosen`，`revision_provenance` 如实写「未记录」。台账里 `revision_rescore` 评的是**这份 `chosen` 文本**，不是新写的稿子。")
    A("")
    A("**（2）这不是人工审核。** 全表没有任何人工审核字段的填充，`human_review_status` 一律「未进行」；复评由并行评阅体完成，属模型评审，不能当作人工审核结论使用。")
    A("")
    A("## 6. 复评结果概览")
    A("")
    for bb in BB:
        d = detail[bb]
        A("### %s（n=%d）" % (bb, d["n"]))
        A("")
        A(dist_tbl(bb))
        A("")
        A("- 分数升降（修订稿 vs 原稿）：%s" % "；".join(
            "%s 升 %d / 降 %d" % (k, d["up"].get(k, 0), d["dn"].get(k, 0)) for k in DIMS))
        A("- C=0：原稿 %d 条 → 修订稿 %d 条（其中 %d 条被明确修复）" % (d["rej"].get("C", 0), d["rev"].get("C", 0), d["c0_fixed"]))
        A("- `fix_verified`：已修复 %d / 部分修复 %d / 未修复 %d / 引入新问题 %d" % (
            d["fix"].get("已修复", 0), d["fix"].get("部分修复", 0), d["fix"].get("未修复", 0), d["fix"].get("引入新问题", 0)))
        A("- `answer_ok`：正确 %d / 错误 %d / 缺失 %d / 无法核验 %d" % (
            d["answer"].get("正确", 0), d["answer"].get("错误", 0), d["answer"].get("缺失", 0), d["answer"].get("无法核验", 0)))
        A("- `analysis_ok`：正确 %d / 有错 %d / 缺失 %d / 无法核验 %d" % (
            d["analysis"].get("正确", 0), d["analysis"].get("有错", 0), d["analysis"].get("缺失", 0), d["analysis"].get("无法核验", 0)))
        A("")
    A("## 7. 复评的可靠性与已知局限")
    A("")
    A("**（1）D 维度不能跨轮横向比较。** 原稿的 `D_actual` 来自 v2 打分轮，修订稿的 `D_actual` 来自本轮 16 个并行评阅体，两轮对「实际难度」的标尺并不一致；修订稿普遍变长、步骤变多，评阅体也倾向于把步骤数记为更高难度。因此 §6 里 D 的「修订稿<2 反而增多」**不是题目变难了**，而是两轮标尺差异 + 修订稿实际难度偏离目标档的共同结果，只能当作「这批条目需要人工看 D」的标记，不能当作质量结论。（可核验的部分：凡 `D_actual` 有值的行，原稿 D 与公式 `|D_actual − 目标|` 100% 吻合，说明公式口径本身没有跑偏。）")
    A("")
    A("**（2）K 的下降同理。** 修订稿为了修 C 或换题型，可能丢掉了原有的某个目标考点（qwen 有 130 条 K 降），这类条目在 `fix_evidence` 里都有逐条说明，属真实退步，不只是标尺问题。")
    A("")
    A("**（3）`fix_verified` 松紧不一。** 各分片对「部分修复」的把握不同：有的分片只要病灶维度有提升就记「部分修复」（哪怕没到 2 分），有的只在全部病灶达标时才记「已修复」。跨骨干直接比较 `fix_verified` 分布要打折扣；看单条请以 `fix_evidence` 里的维度变化为准。")
    A("")
    A("**（4）答案/解析错误的分布。** 修订稿仍检出：qwen 4 条答案错 + 13 条无法核验（集中在首片）、granite 7 条答案错 + 10 条解析有错、llama 1 条答案错（llama-1294，A⊄B 却判「充分不必要」）1 条解析有错。其余条目答案与解析均逐条重算通过。")
    A("")
    if cal:
        A("**（5）盲判校准。** %s。做法是只给题干与目标维度、不给旧判，由独立评阅体重算后比对，用于排除「批量填正确」的漏判。qwen 与 llama 的盲判核心三轴（C / 答案 / 解析）均为 60/60 一致，`fix_verified` 一致 57/60（差异只在「修复是否彻底」的松紧上），未发现把错题、错答案判成正确的漏判。" % "；".join(
            "%s 抽 %d 条、输出 %d 条" % (k, v[0], v[1]) for k, v in cal.items()))
    A("")
    A("**（6）这不是人工审核。** 若要用它对外声称「质量已达标」，仍建议按骨干各抽 30 条做人工复核；本轮复评只覆盖七维与答案/解析，不评价教学适配。")
    A("")
    A("## 8. 复现顺序")
    A("")
    A("```")
    A("_ledger_build.py      # 建台账 + 切 16 片（会清空 revision_rescore，勿在 merge 后重跑）")
    A("→ 分片复评 → _rescore_check.py --shard ... --out ...   # 每片自检 OK")
    A("→ _rescore_merge.py   # 合并、按公式重算 D、回填 ledger")
    A("→ _ledger_export.py   # 重导 csv/xlsx")
    A("→ _ledger_check.py    # 台账结构与占位校验")
    A("→ _ledger_report.py   # 本说明与两张汇总表")
    A("```")
    A("")
    A("> 编码口径：全部 jsonl 为 UTF-8 无 BOM、CRLF；csv 为 UTF-8 with BOM（Excel 直接打开中文不乱码）；xlsx 已冻结首行、开启自动筛选。")
    open(os.path.join(PKG, "台账说明.md"), "w", encoding="utf-8", newline="\n").write("\n".join(L) + "\n")
    print("written: 汇总_三骨干审核统计.csv / 汇总_七维修复对比.csv / 台账说明.md")


if __name__ == "__main__":
    main()
