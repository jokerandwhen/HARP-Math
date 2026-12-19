# -*- coding: utf-8 -*-
"""补齐 qwen-1489 的 D_actual（原复评体漏填）并同步 D 与证据说明"""
import json

P = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204\台账_逐对\_rescore_out\rescore_s05.jsonl"
rows, hit = [], 0
for l in open(P, encoding="utf-8"):
    if not l.strip():
        continue
    r = json.loads(l)
    if r["pair_id"] == "qwen-1489":
        hit += 1
        r["D_actual"] = "L2"
        r["D"] = 2
        ev = r["fix_evidence"].rstrip("。")
        r["fix_evidence"] = ev + "；D：D_actual=L2 与目标 L2 同档记 2（2026-12-06 补充判定：修订稿需对 a 分类讨论并验证 B⊆A，属两步推理量级）"
    rows.append(r)
assert hit == 1, hit
with open(P, "w", encoding="utf-8", newline="") as f:
    for r in rows:
        f.write(json.dumps(r, ensure_ascii=False) + "\r\n")
print("patched", len(rows))
