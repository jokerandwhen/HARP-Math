# -*- coding: utf-8 -*-
"""从 s02–s05（全部判「正确」的 1,200 条）抽 60 条做盲判校准：只给题干+targets，不给任何判定"""
import json, os, random

OUT = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204\台账_逐对"
QA = os.path.join(OUT, "_qa_calib")
os.makedirs(QA, exist_ok=True)

sh = {}
for i in (2, 3, 4, 5):
    for l in open(os.path.join(OUT, "_rescore_input", "shard_%d.jsonl" % i), encoding="utf-8"):
        if l.strip():
            r = json.loads(l)
            sh[r["pair_id"]] = r

random.seed(20261206)
picks = random.sample(sorted(sh), 60)
rows = []
for tag in picks:
    r = sh[tag]
    rows.append({"tag": tag[:10], "backbone": r["backbone"], "condition_id": r["condition_id"],
                 "targets": r["targets"], "revision_text": r["revision_text"]})
rows.sort(key=lambda x: x["tag"])
with open(os.path.join(QA, "calib_in.jsonl"), "w", encoding="utf-8", newline="\r\n") as f:
    for r in rows:
        f.write(json.dumps(r, ensure_ascii=False) + "\r\n")
json.dump({"picks": picks}, open(os.path.join(QA, "calib_key.json"), "w", encoding="utf-8"), ensure_ascii=False)
print("sampled", len(rows), "->", os.path.join(QA, "calib_in.jsonl"))
