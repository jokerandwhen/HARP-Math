# -*- coding: utf-8 -*-
"""审计口径复核：C=0 的 C_e 必须显式表明题干层面依据（仅补措辞，不改分数）
同时做一次 分数 vs c_reason_type 的一致性体检。
"""
import json, os, glob, re, collections

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
CORR = os.path.join(PKG, "_v2_work", "corrections")

STEM = re.compile(r"题干|题面|题设|选项|待证|命题为假|无正确|多个正确|条件不足|小问|定义域|边界|退化")
CLAUSE = {
    "no_correct_option": "；四个选项均不等于该值，单选无正确选项",
    "impossible_premise": "；题设内在矛盾，任务不成立",
    "false_proposition": "；待证命题为假",
    "multi_correct_option": "；单选出现多个正确选项",
}
FIELDS = ["backbone", "condition_id", "candidate_idx", "task", "new_C", "new_C_e",
          "err_patch", "flags_patch", "c_reason_type", "reason"]

fixed = 0
anomaly = []
for p in sorted(glob.glob(os.path.join(CORR, "*.jsonl"))):
    lines = [l for l in open(p, encoding="utf-8") if l.strip()]
    out = []
    for l in lines:
        r = json.loads(l)
        c, t = r["new_C"], r["c_reason_type"]
        if c == 0 and t in ("answer_only", "ok"):
            anomaly.append(("C=0 but answer_only/ok", r["backbone"], r["condition_id"], r["candidate_idx"]))
        if c == 2 and t in ("impossible_premise", "false_proposition", "no_correct_option", "multi_correct_option"):
            anomaly.append(("C=2 but stem-defect type", r["backbone"], r["condition_id"], r["candidate_idx"]))
        if c is None and t in ("answer_only", "ok"):
            anomaly.append(("C=null but answer_only/ok", r["backbone"], r["condition_id"], r["candidate_idx"]))
        if c == 0 and t in CLAUSE and not STEM.search(r["new_C_e"] or ""):
            ce = (r["new_C_e"] or "").rstrip("。； ")
            r["new_C_e"] = ce + CLAUSE[t]
            fixed += 1
        out.append(json.dumps({k: r[k] for k in FIELDS}, ensure_ascii=False))
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        for l in out:
            f.write(l + "\n")

print("补措辞", fixed, "条")
print("一致性异常", len(anomaly))
for a in anomaly[:20]:
    print("  ", a)
