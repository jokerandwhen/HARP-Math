# -*- coding: utf-8 -*-
"""查看抽样，便于人工设定纠正范式（种子）"""
import json, os, random

INP = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204\_v2_work\rejudge_input"
random.seed(7)
for bb in ["qwen", "granite", "llama"]:
    items = []
    for f in sorted(os.listdir(INP)):
        if f.startswith("rejudge_%s_part" % bb):
            for line in open(os.path.join(INP, f), encoding="utf-8"):
                if line.strip():
                    items.append(json.loads(line))
    c0 = [x for x in items if x["task"] == "C0_rejudge"]
    print("=" * 30, bb, "C0", len(c0))
    for x in random.sample(c0, 3):
        print("-" * 20)
        print(x["condition_id"], x["candidate_idx"], "| targets", x["targets"])
        print("PROMPT:", (x["prompt"] or "")[:60].replace("\n", " "))
        print("RAW:", (x["raw_output"] or "")[:700].replace("\n", " ⏎ "))
        print("OLD_C_e:", x["old_C_e"])
        print("OLD_err:", x["old_err"])
    empt = [x for x in items if x["task"] == "fill_C_e"]
    if empt:
        x = empt[0]
        print("### fill_C_e sample", x["condition_id"], x["candidate_idx"], "old_C", x["old_C"])
        print("RAW:", (x["raw_output"] or "")[:500].replace("\n", " ⏎ "))
        print("OLD_err:", x["old_err"])
