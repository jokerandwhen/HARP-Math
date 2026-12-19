# -*- coding: utf-8 -*-
"""稽核 C 维度是否按规则执行：C=0 的理由必须落在题干/选项/命题本身，不能是答案或解析错误"""
import json, os, re, collections

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
MERGED = os.path.join(PKG, "merged")
NAMES = ["qwen", "granite", "llama"]

ANS = re.compile(r"答案|解析|所给解答|参考解答|解答|原文解析")
ERR = re.compile(r"错|不符|不对|矛盾|偏差|与.{0,6}不一致|实际为|应为|给出")
STEM = re.compile(r"题干|题面|题设|选项|待证|命题为假|无正确|多个正确|条件不足|小问|定义域|边界|退化")

stat = {}
samples = collections.defaultdict(list)
for n in NAMES:
    rows = [json.loads(l) for l in open(os.path.join(MERGED, "merged_%s_7505.jsonl" % n), encoding="utf-8") if l.strip()]
    c0 = [r for r in rows if r.get("C") == 0]
    empty_ce = [r for r in rows if (r.get("C_e") or "").strip() == ""]
    susp = []
    for r in c0:
        ce = (r.get("C_e") or "") + " ‖ " + (r.get("err") or "")
        if ANS.search(ce) and ERR.search(ce):
            # 是否同时给出了题干层面的缺陷
            ce_only = (r.get("C_e") or "")
            stem_hit = bool(STEM.search(ce_only))
            susp.append((r, stem_hit))
    only_ans = [x for x in susp if not x[1]]
    stat[n] = dict(rows=len(rows), c0=len(c0), c0_pct=round(100.0 * len(c0) / len(rows), 1),
                   ce_empty=len(empty_ce), susp=len(susp), only_ans=len(only_ans))
    for r, _ in only_ans[:6]:
        samples[n].append({"cid": r["condition_id"], "idx": r["candidate_idx"],
                           "C_e": (r.get("C_e") or "")[:160], "err": (r.get("err") or "")[:160]})

for n in NAMES:
    print(n, stat[n])
print()
for n in NAMES:
    print("==", n, "疑似仅以答案/解析错误判 C=0：")
    for s in samples[n]:
        print("  ", s["cid"], s["idx"], "|", s["C_e"])
        print("      err:", s["err"])
json.dump(stat, open(os.path.join(MERGED, "c_audit.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
