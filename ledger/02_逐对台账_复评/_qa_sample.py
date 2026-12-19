# -*- coding: utf-8 -*-
"""抽 8 条能从答案直接验算的修订稿，打印全文供人工复核"""
import json, re

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
OUT = PKG + r"\台账_逐对"

sh = {}
for i in range(1, 6):
    for l in open(OUT + r"\_rescore_input\shard_%d.jsonl" % i, encoding="utf-8"):
        if l.strip():
            r = json.loads(l)
            sh[r["pair_id"]] = r
out = {}
for i in range(1, 6):
    p = OUT + r"\_rescore_out\rescore_s%02d.jsonl" % i
    try:
        for l in open(p, encoding="utf-8"):
            if l.strip():
                r = json.loads(l)
                out[r["pair_id"]] = r
    except FileNotFoundError:
        pass

picked = []
for tag, r in sh.items():
    t = r["revision_text"]
    m = re.search(r"答案[：:]\s*([^\n【]{1,40})", t)
    if not m:
        continue
    ans = m.group(1).strip()
    if re.fullmatch(r"[-−]?\d+(\.\d+)?", ans) or re.fullmatch(r"[A-D]", ans):
        if len(t) < 700:
            picked.append((tag, ans, t, out.get(tag)))
picked.sort(key=lambda x: x[0])
print("候选条数", len(picked))
for tag, ans, t, o in picked[:8]:
    print("=" * 25, tag, "答案=", ans)
    print(t)
    if o:
        print("--judge C=%s ans=%s ana=%s D=%s fix=%s" % (o["C"], o["answer_ok"], o["analysis_ok"], o["D"], o["fix_verified"]))
        print("--C_e:", o["C_e"][:180])
