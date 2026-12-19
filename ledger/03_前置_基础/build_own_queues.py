# -*- coding: utf-8 -*-
"""按各骨干自己 1,501 对的条件集重建 5 候选评分队列，并核算已有评分缺口。"""
import json, os, glob, collections

ROOT = r"c:\path\to\HARP"
PKG = os.path.join(ROOT, "HARP_DPO补评任务包_20261204")
DATA = os.path.join(ROOT, "_harp_work", "HARP_偏好对构建包_2026-11-28", "01_数据")
DIMS = ["C", "K", "D", "R", "M", "S", "U"]
LV = {"L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}
CH = 30

meta = {}
for line in open(os.path.join(DATA, "候选池_27410.jsonl"), encoding="utf-8"):
    if line.strip():
        r = json.loads(line)
        meta.setdefault(r["condition_id"], r)
by_prompt = {r["prompt"].strip(): cid for cid, r in meta.items()}


def load_pairs(p):
    t = open(p, encoding="utf-8").read().strip()
    return json.loads(t) if t.startswith("[") else [json.loads(x) for x in t.splitlines() if x.strip()]


def build(name, pairs_path, pool_path):
    pairs = load_pairs(pairs_path)
    cids = sorted({by_prompt[p["conversations"][0]["value"].strip()] for p in pairs})
    pool = collections.defaultdict(list)
    for line in open(pool_path, encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            if r["condition_id"] in set(cids):
                pool[r["condition_id"]].append(r)
    rows = []
    for cid in cids:
        for r in sorted(pool[cid], key=lambda x: x["candidate_idx"]):
            m = meta[cid]
            rows.append({"condition_id": cid, "candidate_idx": r["candidate_idx"],
                         "level": m["level"], "targets": m["targets"],
                         "prompt": m["prompt"], "raw_output": r.get("raw_output"),
                         "truncated": r.get("truncated", False)})
    out = os.path.join(PKG, "queue_%s_own" % name)
    os.makedirs(out, exist_ok=True)
    for old in glob.glob(os.path.join(out, "chunk_*.jsonl")):
        os.remove(old)
    for i in range(0, len(rows), CH):
        with open(os.path.join(out, "chunk_%03d.jsonl" % (i // CH)), "w", encoding="utf-8") as f:
            for r in rows[i:i + CH]:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(name, "conditions:", len(cids), "rows:", len(rows),
          "per-cond:", dict(collections.Counter(c for c in collections.Counter(r["condition_id"] for r in rows).values())))

    # 已有评分覆盖（旧队列 scores_xxx + 新 queue_xxx_own 的交集）
    have = set()
    for d in [os.path.join(PKG, "scores_" + name)]:
        for f in glob.glob(os.path.join(d, "chunk_*.jsonl")):
            for line in open(f, encoding="utf-8"):
                if line.strip():
                    r = json.loads(line)
                    have.add((r["condition_id"], r["candidate_idx"]))
    need = [(r["condition_id"], r["candidate_idx"]) for r in rows]
    miss = [k for k in need if k not in have]
    print(name, "already scored:", len(need) - len(miss), "missing:", len(miss))


build("granite", os.path.join(ROOT, "granite_pairs", "dpo_pairs_granite", "train.json"),
      os.path.join(ROOT, "granite_eval100", "granite_sft_cand_5450x5.jsonl"))
build("llama", os.path.join(ROOT, "llama_dpo_1501", "data", "train.json"),
      os.path.join(ROOT, "llama_agent_pkg", "llama_cand_5482x5.jsonl"))
