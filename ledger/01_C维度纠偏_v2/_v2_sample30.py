# -*- coding: utf-8 -*-
"""抽检取样：从已纠正行里分层抽 30 条，生成盲判输入（不含旧判与新判）+ 答案键"""
import json, os, glob, random, collections

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
WORK = os.path.join(PKG, "_v2_work")
random.seed(20261205)

corr = []
for p in sorted(glob.glob(os.path.join(WORK, "corrections", "*.jsonl"))):
    if os.path.basename(p) == "seed.jsonl":
        continue
    for line in open(p, encoding="utf-8"):
        if line.strip():
            corr.append(json.loads(line))

by = collections.defaultdict(list)
for c in corr:
    by[c["backbone"]].append(c)
print({k: len(v) for k, v in by.items()})

# 输入分片里的原文
text = collections.defaultdict(dict)
for p in glob.glob(os.path.join(WORK, "rejudge_input", "*.jsonl")):
    for line in open(p, encoding="utf-8"):
        if line.strip():
            x = json.loads(line)
            text[x["backbone"]][(x["condition_id"], x["candidate_idx"])] = x

quota = {"qwen": 8, "granite": 14, "llama": 8}
picked = []
for bb, n in quota.items():
    pool = by[bb]
    # 保证 0/2/null 三类都抽到
    strata = collections.defaultdict(list)
    for c in pool:
        strata[str(c["new_C"])].append(c)
    take = []
    for k in ["0", "2", "None"]:
        if strata.get(k):
            take.append(random.choice(strata[k]))
    rest = [c for c in pool if c not in take]
    take += random.sample(rest, max(0, n - len(take)))
    picked += take[:n]

keys, inp = [], []
for i, c in enumerate(picked):
    k = (c["condition_id"], c["candidate_idx"])
    t = text[c["backbone"]][k]
    tag = "A%02d" % (i + 1)
    keys.append({"tag": tag, "backbone": c["backbone"], "condition_id": k[0], "candidate_idx": k[1],
                 "new_C": c["new_C"], "reason_type": c.get("c_reason_type")})
    inp.append({"tag": tag, "question_type": t.get("question_type"), "targets": t.get("targets"),
                "stem": t.get("stem"), "analysis_head": t.get("analysis_head")})

with open(os.path.join(WORK, "audit30_input.jsonl"), "w", encoding="utf-8", newline="\n") as f:
    for x in inp:
        f.write(json.dumps(x, ensure_ascii=False) + "\n")
json.dump(keys, open(os.path.join(WORK, "audit30_key.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("sampled", len(inp), collections.Counter(str(k["new_C"]) for k in keys))
