# -*- coding: utf-8 -*-
"""把现有 1,501 对与候选池/七维评分对齐，补出中间过程台账（不重选、不改配对）。"""
import json, os, glob, collections, csv

ROOT = r"c:\path\to\HARP"
SUPP = os.path.join(ROOT, "dpo_supplement_20261203")
PKG = os.path.join(ROOT, "HARP_DPO补评任务包_20261204")
DATA = os.path.join(ROOT, "_harp_work", "HARP_偏好对构建包_2026-11-28", "01_数据")
OUT = PKG

DIMS = ["C", "K", "D", "R", "M", "S", "U"]
LV = {"L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}


def norm(v):
    if v is None:
        return None
    if isinstance(v, list):
        if not v or any(x is None for x in v):
            return None
        if all(x == 2 for x in v):
            return 2
        if all(x == 0 for x in v):
            return 0
        return 1
    return v


def targeted_dims(r, tobj):
    def dim(k):
        v = r.get(k)
        if k == "D":
            a = r.get("D_actual")
            if a not in LV and isinstance(v, str) and v in LV:
                a = v
            t = tobj.get("D")
            if a in LV and t in LV:
                diff = abs(LV[a] - LV[t])
                return 2 if diff == 0 else (1 if diff == 1 else 0)
            return norm(v) if v in (0, 1, 2, None) else None
        if k == "R" and isinstance(v, list):
            ts = set(tobj.get("R") or [])
            if not ts:
                return None
            have = set(v)
            return 2 if ts <= have else (0 if not (ts & have) else 1)
        if k == "M" and isinstance(v, str):
            if v.isdigit():
                return int(v)
            tm = tobj.get("M")
            ts = set(tm) if isinstance(tm, list) else ({tm} if tm else set())
            if not ts:
                return None
            return 2 if v in ts else (1 if len(ts) > 1 else 0)
        return norm(v)
    return {k: dim(k) for k in DIMS}


def load_meta():
    meta = {}
    for line in open(os.path.join(DATA, "候选池_27410.jsonl"), encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            meta.setdefault(r["condition_id"], r)
    return meta


def load_pool(path):
    pool = collections.defaultdict(list)
    for line in open(path, encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            pool[r["condition_id"]].append(r)
    return pool


def load_scores_qwen():
    rows = {}
    for fn in ["已判_DeepSeek_2270.jsonl", "已筛_qwenflash_12257.jsonl"]:
        for line in open(os.path.join(DATA, fn), encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                rows[(r["condition_id"], r["candidate_idx"])] = ("old", r)
    for f in glob.glob(os.path.join(SUPP, "scores", "chunk_*.jsonl")):
        for line in open(f, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                rows[(r["condition_id"], r["candidate_idx"])] = ("new", r)
    return rows


def load_scores_dir(*dirs):
    rows = {}
    for d in dirs:
        for f in glob.glob(os.path.join(d, "chunk_*.jsonl")):
            for line in open(f, encoding="utf-8"):
                if line.strip():
                    r = json.loads(line)
                    rows[(r["condition_id"], r["candidate_idx"])] = ("new", r)
    return rows


def load_pairs(path):
    txt = open(path, encoding="utf-8").read().strip()
    if txt.startswith("["):
        return json.loads(txt)
    return [json.loads(line) for line in txt.splitlines() if line.strip()]


def text_of(v):
    if isinstance(v, dict):
        return (v.get("value") or "").strip()
    return (v or "").strip()


def audit(name, pairs_path, pool_path, scores, meta, out_csv):
    by_prompt = {r["prompt"].strip(): cid for cid, r in meta.items()}
    pool = load_pool(pool_path)
    pairs = load_pairs(pairs_path)
    matched, no_cid, no_idx = 0, 0, 0
    recs = []
    idx_dist = collections.Counter()
    hmatch = 0
    for p in pairs:
        prompt = p["conversations"][0]["value"].strip()
        cid = by_prompt.get(prompt)
        if not cid:
            no_cid += 1
            continue
        rej = text_of(p.get("rejected"))
        idx = None
        for c in pool.get(cid, []):
            if (c.get("raw_output") or "").strip() == rej:
                idx = c["candidate_idx"]
                break
        if idx is None:
            no_idx += 1
            continue
        key = (cid, idx)
        if key not in scores:
            no_idx += 1
            continue
        src, r = scores[key]
        tobj = (meta.get(cid).get("targets") or {})
        d = targeted_dims(r, tobj)
        H = sum(1 for x in DIMS if d[x] == 2)
        # V1 最优
        cand = {}
        for c in pool.get(cid, []):
            k2 = (cid, c["candidate_idx"])
            if k2 in scores:
                cand[c["candidate_idx"]] = targeted_dims(scores[k2][1], tobj)
        els = {i: v for i, v in cand.items()
               if all(v[x] is not None for x in DIMS) and any(v[x] in (0, 1) for x in DIMS)}
        best = None
        if els:
            hs = {i: sum(1 for x in DIMS if v[x] == 2) for i, v in els.items()}
            m = min(hs.values())
            best = min(i for i, h in hs.items() if h == m)
        same = (best == idx)
        if same:
            hmatch += 1
        idx_dist[idx] += 1
        recs.append({"condition_id": cid, "rejected_idx": idx, "H": H,
                     **{k: d[k] for k in DIMS}, "D_actual": r.get("D_actual"),
                     "score_src": src, "v1_best_idx": best, "same_as_v1": int(same)})
        matched += 1
    print("==", name, "pairs:", len(pairs), "matched:", matched,
          "no_condition:", no_cid, "no_candidate:", no_idx)
    print("   rejected idx dist:", dict(sorted(idx_dist.items())))
    print("   H dist:", dict(sorted(collections.Counter(r["H"] for r in recs).items())))
    print("   same as V1 best:", hmatch, "/", matched)
    if recs:
        with open(out_csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(recs[0].keys()))
            w.writeheader()
            w.writerows(recs)


meta = load_meta()
audit("qwen",
      os.path.join(SUPP, "harp_dpo_v1_1501.jsonl"),
      os.path.join(DATA, "候选池_27410.jsonl"),
      load_scores_qwen(), meta, os.path.join(OUT, "audit_qwen_1501.csv"))
audit("granite",
      os.path.join(ROOT, "granite_pairs", "dpo_pairs_granite", "train.json"),
      os.path.join(ROOT, "granite_eval100", "granite_sft_cand_5450x5.jsonl"),
      load_scores_dir(os.path.join(PKG, "scores_granite"),
                      os.path.join(PKG, "scores_granite_missing")), meta,
      os.path.join(OUT, "audit_granite_1501.csv"))
audit("llama",
      os.path.join(ROOT, "llama_dpo_1501", "data", "train.json"),
      os.path.join(ROOT, "llama_agent_pkg", "llama_cand_5482x5.jsonl"),
      load_scores_dir(os.path.join(PKG, "scores_llama"),
                      os.path.join(PKG, "scores_llama_missing")), meta,
      os.path.join(OUT, "audit_llama_1501.csv"))
