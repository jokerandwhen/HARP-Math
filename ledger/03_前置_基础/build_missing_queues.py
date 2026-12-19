# -*- coding: utf-8 -*-
"""从 own 队列中剔除已有评分，生成仅含缺口的评分队列。"""
import json, os, glob, collections

PKG = r"c:\path\to\HARP\HARP_DPO补评任务包_20261204"
CH = 30

for name in ["granite", "llama"]:
    qdir = os.path.join(PKG, "queue_%s_own" % name)
    sdir = os.path.join(PKG, "scores_" + name)
    have = set()
    for f in glob.glob(os.path.join(sdir, "chunk_*.jsonl")):
        for line in open(f, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                have.add((r["condition_id"], r["candidate_idx"]))
    rows = []
    for f in sorted(glob.glob(os.path.join(qdir, "chunk_*.jsonl"))):
        for line in open(f, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                if (r["condition_id"], r["candidate_idx"]) not in have:
                    rows.append(r)
    out = os.path.join(PKG, "queue_%s_missing" % name)
    os.makedirs(out, exist_ok=True)
    for old in glob.glob(os.path.join(out, "chunk_*.jsonl")):
        os.remove(old)
    for i in range(0, len(rows), CH):
        with open(os.path.join(out, "chunk_%03d.jsonl" % (i // CH)), "w", encoding="utf-8") as f:
            for r in rows[i:i + CH]:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(name, "missing rows:", len(rows), "chunks:", (len(rows) + CH - 1) // CH)
