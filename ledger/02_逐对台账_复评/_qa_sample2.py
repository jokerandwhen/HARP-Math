# -*- coding: utf-8 -*-
"""从 s02-s05 抽可验算条目，输出精简版（题干+答案+判定）供人工复核"""
import json, re, random

OUT = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204\台账_逐对"
sh = {}
for i in (2, 3, 4, 5):
    for l in open(OUT + r"\_rescore_input\shard_%d.jsonl" % i, encoding="utf-8"):
        if l.strip():
            r = json.loads(l)
            sh[r["pair_id"]] = r
out = {}
for i in (2, 3, 4, 5):
    for l in open(OUT + r"\_rescore_out\rescore_s%02d.jsonl" % i, encoding="utf-8"):
        if l.strip():
            r = json.loads(l)
            out[r["pair_id"]] = r

cands = []
for tag, r in sh.items():
    t = r["revision_text"]
    m = re.search(r"答案[：:]\s*([^\n【]{1,30})", t)
    if not m:
        continue
    ans = m.group(1).strip()
    if re.fullmatch(r"[-−]?\d+(\.\d+)?", ans) and len(t) < 800:
        cands.append((tag, ans, t))
cands.sort(key=lambda x: x[0])
random.seed(20261206)
pick = random.sample(cands, 12) if len(cands) >= 12 else cands
print("可验算候选", len(cands), "抽", len(pick))
for tag, ans, t in sorted(pick):
    o = out[tag]
    print("=" * 22, tag, "| 答案", ans, "| judge", o["answer_ok"], o["analysis_ok"], "C=", o["C"])
    print(t[:620].replace("\n", " ⏎ "))
