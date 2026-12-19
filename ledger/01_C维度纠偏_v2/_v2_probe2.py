# -*- coding: utf-8 -*-
"""检查各 queue 目录的内容归属：同一 (cid,idx) 在不同队列里的 raw_output 是否相同"""
import json, os, glob, re

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
MERGED = os.path.join(PKG, "merged")

def load_dir(d):
    out = {}
    for f in glob.glob(os.path.join(PKG, d, "chunk_*.jsonl")):
        for line in open(f, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                out[(r["condition_id"], r["candidate_idx"])] = r
    return out

dirs = {}
for d in ["queue", "queue_granite", "queue_llama", "queue_granite_missing", "queue_llama_missing"]:
    dirs[d] = load_dir(d)
    print(d, len(dirs[d]), "keys of a row:", list(next(iter(dirs[d].values())).keys()))

# 取 qwen 的一条可疑行
ANS = re.compile(r"答案|解析|所给解答|参考解答|解答|原文解析")
ERR = re.compile(r"错|不符|不对|矛盾|偏差|与.{0,6}不一致|实际为|应为|给出")
rows = [json.loads(l) for l in open(os.path.join(MERGED, "merged_qwen_7505.jsonl"), encoding="utf-8") if l.strip()]
susp = [r for r in rows if r.get("C") == 0 and ANS.search((r.get("C_e") or "") + " ‖ " + (r.get("err") or "")) and ERR.search((r.get("C_e") or "") + " ‖ " + (r.get("err") or ""))]
print("qwen susp", len(susp))
r = susp[0]
k = (r["condition_id"], r["candidate_idx"])
print("\nCID", k)
print("C_e:", r["C_e"][:300])
print("err:", r["err"][:300])
for d in ["queue", "queue_granite", "queue_llama"]:
    if k in dirs[d]:
        q = dirs[d][k]
        print("\n--", d, "--")
        print("prompt[:200]:", (q.get("prompt") or "")[:200])
        print("raw[:400]:", (q.get("raw_output") or "")[:400])
        print("targets:", q.get("targets"))

# 同一 cid 在 queue 与 queue_granite 里的 prompt 是否一致
same = diff = 0
for k, q in dirs["queue"].items():
    if k in dirs["queue_granite"]:
        if (q.get("prompt") or "").strip() == (dirs["queue_granite"][k].get("prompt") or "").strip():
            same += 1
        else:
            diff += 1
print("\nqueue vs queue_granite 同键 prompt 相同/不同:", same, diff)
# raw_output 相同?
rs = rd = 0
for k, q in list(dirs["queue"].items())[:300]:
    if k in dirs["queue_granite"]:
        if (q.get("raw_output") or "").strip() == (dirs["queue_granite"][k].get("raw_output") or "").strip():
            rs += 1
        else:
            rd += 1
print("前300同键 raw_output 相同/不同:", rs, rd)
