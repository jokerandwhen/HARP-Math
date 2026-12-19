# -*- coding: utf-8 -*-
"""打印某条候选的题干/解析/答案全文，供重判时核对
用法：python _v2_show.py --bb qwen --cid EXISTING_xxx --idx 2
"""
import json, argparse, os

PKG = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("--bb", required=True, choices=["qwen", "granite", "llama"])
ap.add_argument("--cid", required=True)
ap.add_argument("--idx", required=True, type=int)
a = ap.parse_args()

p = os.path.join(PKG, "_v2_work", "text", "%s_full.jsonl" % a.bb)
hit = None
for line in open(p, encoding="utf-8"):
    if not line.strip():
        continue
    r = json.loads(line)
    if r["condition_id"] == a.cid and r["candidate_idx"] == a.idx:
        hit = r
        break
if not hit:
    print("NOT FOUND")
else:
    print("=" * 20, "prompt")
    print(hit.get("prompt") or "")
    print("=" * 20, "raw_output")
    print(hit.get("raw_output") or "")
