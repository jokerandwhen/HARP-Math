# -*- coding: utf-8 -*-
"""v2 provenance：逐行复现合并来源，统计每条评分来自哪一轮/哪个盘/哪一片"""
import json, os, glob, collections

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
ROOT = r"C:\path\to\HARP"
DATA = os.path.join(ROOT, "_harp_work", "HARP_偏好对构建包_2026-11-28", "01_数据")
SUPP = os.path.join(ROOT, "dpo_supplement_20261203")
OUT = os.path.join(PKG, "_v2_work")


def load_dir_tag(d, tag):
    out = {}
    for f in sorted(glob.glob(os.path.join(PKG, d, "chunk_*.jsonl"))):
        chunk = os.path.basename(f)[:-6]
        for line in open(f, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                out[(r["condition_id"], r["candidate_idx"])] = "%s/%s" % (tag, chunk)
    return out


def load_hist(fn):
    out = {}
    for line in open(os.path.join(DATA, fn), encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            out[(r["condition_id"], r["candidate_idx"])] = "hist/" + fn
    return out


def load_supp_scores():
    """dpo_supplement_20261203/scores = Qwen 本轮新判 2,851 行"""
    out = {}
    for f in sorted(glob.glob(os.path.join(SUPP, "scores", "chunk_*.jsonl"))):
        chunk = os.path.basename(f)[:-6]
        for line in open(f, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                out[(r["condition_id"], r["candidate_idx"])] = "new2026/scores/" + chunk
    return out


# 复现 merge_7505.py 的加载顺序（后加载覆盖先加载）
prov = {}
q = load_hist("已判_DeepSeek_2270.jsonl")
q.update(load_hist("已筛_qwenflash_12257.jsonl"))
q.update(load_supp_scores())
prov["qwen"] = q
g = load_dir_tag("scores_granite", "granite_base")
g.update(load_dir_tag("scores_granite_missing", "granite_missing"))
prov["granite"] = g
l = load_dir_tag("scores_llama", "llama_base")
l.update(load_dir_tag("scores_llama_missing", "llama_missing"))
prov["llama"] = l

res = {}
for bb in ["qwen", "granite", "llama"]:
    rows = [json.loads(x) for x in open(os.path.join(PKG, "merged_v2", "merged_%s_7505.jsonl" % bb), encoding="utf-8") if x.strip()]
    c = collections.Counter()
    missing = 0
    for r in rows:
        k = (r["condition_id"], r["candidate_idx"])
        c[prov[bb].get(k, "UNKNOWN")] += 1
        missing += k not in prov[bb]
    res[bb] = {"rows": len(rows), "unknown": missing, "sources": dict(sorted(c.items()))}
    print("==", bb, len(rows), "unknown", missing)
    for k, v in sorted(c.items()):
        print("   %-42s %5d" % (k, v))

# 分轮汇总
def bucket(bb, tag):
    return sum(v for k, v in res[bb]["sources"].items() if k.startswith(tag))

summary = {}
for bb in res:
    d = res[bb]["sources"]
    if bb == "qwen":
        summary[bb] = {
            "历史_DeepSeek_2270": bucket(bb, "hist/已判_DeepSeek"),
            "历史_qwenflash_12257": bucket(bb, "hist/已筛_qwenflash"),
            "本轮2026-12-04新判_scores": bucket(bb, "new2026/scores"),
        }
    elif bb == "granite":
        def cnum(k):
            return int(k.rsplit("/", 1)[-1][6:])
        summary[bb] = {
            "scores_granite_旧盘chunk000-094": sum(v for k, v in d.items() if k.startswith("granite_base/") and cnum(k) <= 94),
            "scores_granite_chunk095-250": sum(v for k, v in d.items() if k.startswith("granite_base/") and cnum(k) >= 95),
            "scores_granite_missing_本轮补评": bucket(bb, "granite_missing"),
        }
    else:
        summary[bb] = {
            "scores_llama_旧盘": bucket(bb, "llama_base"),
            "scores_llama_missing_本轮补评": bucket(bb, "llama_missing"),
        }
json.dump({"per_source": res, "by_round": summary},
          open(os.path.join(OUT, "provenance_stats.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(json.dumps(summary, ensure_ascii=False, indent=2))
