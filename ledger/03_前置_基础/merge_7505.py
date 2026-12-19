# -*- coding: utf-8 -*-
"""生成三骨干各 7,505 行的完整中间过程评分表（合并 Qwen 条件集盘 + own-condition 补评盘）"""
import json, os, glob, csv, collections

ROOT = r"C:\path\to\HARP"
PKG = os.path.join(ROOT, "HARP_DPO补评任务包_20261204")
DATA = os.path.join(ROOT, "_harp_work", "HARP_偏好对构建包_2026-11-28", "01_数据")
SUPP = os.path.join(ROOT, "dpo_supplement_20261203")
OUT = os.path.join(PKG, "merged")
os.makedirs(OUT, exist_ok=True)

KEYS = ["condition_id", "candidate_idx", "C", "K", "D", "D_actual", "R", "M", "S", "U", "C_e", "err", "flags"]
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
    """与 audit_existing_pairs.py 完全一致的归一口径（D 必须由 D_actual 重算）"""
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


def load_pairs(p):
    t = open(p, encoding="utf-8").read().strip()
    return json.loads(t) if t.startswith("[") else [json.loads(l) for l in t.splitlines() if l.strip()]


def load_pool_by_prompt(p):
    d = {}
    for line in open(p, encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            d.setdefault(r["prompt"].strip(), r["condition_id"])
    return d


def load_dir(d, src="new"):
    rows = {}
    for f in glob.glob(os.path.join(d, "chunk_*.jsonl")):
        for line in open(f, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                rows[(r["condition_id"], r["candidate_idx"])] = (src, r)
    return rows


def load_history():
    rows = {}
    for fn in ["已判_DeepSeek_2270.jsonl", "已筛_qwenflash_12257.jsonl"]:
        p = os.path.join(DATA, fn)
        for line in open(p, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                rows[(r["condition_id"], r["candidate_idx"])] = ("old", r)
    return rows


def build(name, pairs_path, pool_path, score_dirs, hist=None):
    pairs = load_pairs(pairs_path)
    by_prompt = load_pool_by_prompt(pool_path)
    # 骨干 condition_id -> targets（经 prompt 精确匹配回 Qwen 条件池，取冻结 targets）
    pool_prompt = {}
    for line in open(pool_path, encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            pool_prompt.setdefault(r["prompt"].strip(), r["condition_id"])
    meta_prompt = {}
    for line in open(os.path.join(DATA, "候选池_27410.jsonl"), encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            meta_prompt.setdefault(r["prompt"].strip(), (r["condition_id"], r.get("targets") or {}))
    tg = {}
    for p in pairs:
        pr = p["conversations"][0]["value"].strip()
        if pr in pool_prompt and pr in meta_prompt:
            tg[pool_prompt[pr]] = meta_prompt[pr][1]
    rows, srcmap = {}, {}
    if hist:
        rows.update(hist)
    for d in score_dirs:                      # 后加载覆盖先加载（本轮新判优先）
        rows.update(load_dir(d))
    order, missing = [], []
    for p in pairs:
        cid = by_prompt.get(p["conversations"][0]["value"].strip())
        if cid is None:
            continue
        order.append(cid)
    out_rows, miss = [], []
    for cid in order:
        for idx in range(5):
            k = (cid, idx)
            if k not in rows:
                miss.append(k)
                continue
            src, r = rows[k]
            srcmap[k] = src
            nd = targeted_dims(r, tg.get(cid, {}))
            out_rows.append({kk: (nd[kk] if kk in DIMS else r.get(kk)) for kk in KEYS})
    return order, out_rows, srcmap, miss


def dump(name, order, recs, srcmap):
    jp = os.path.join(OUT, "merged_%s_7505.jsonl" % name)
    with open(jp, "w", encoding="utf-8", newline="\r\n") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\r\n")
    cp = os.path.join(OUT, "merged_%s_7505.csv" % name)
    with open(cp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(KEYS + ["score_src"])
        for r in recs:
            row = []
            for k in KEYS:
                v = r[k]
                row.append(json.dumps(v, ensure_ascii=False) if k == "flags" else v)
            w.writerow(row + [srcmap.get((r["condition_id"], r["candidate_idx"]), "")])
    return jp, cp


RES = {}
q_order, q_rows, q_src, q_miss = build(
    "qwen",
    os.path.join(SUPP, "harp_dpo_v1_1501.jsonl"),
    os.path.join(DATA, "候选池_27410.jsonl"),
    [os.path.join(PKG, "scores")], hist=load_history())
RES["qwen"] = (q_order, q_rows, q_src, q_miss, dump("qwen", q_order, q_rows, q_src))

g_order, g_rows, g_src, g_miss = build(
    "granite",
    os.path.join(ROOT, "granite_pairs", "dpo_pairs_granite", "train.json"),
    os.path.join(ROOT, "granite_eval100", "granite_sft_cand_5450x5.jsonl"),
    [os.path.join(PKG, "scores_granite"), os.path.join(PKG, "scores_granite_missing")])
RES["granite"] = (g_order, g_rows, g_src, g_miss, dump("granite", g_order, g_rows, g_src))

l_order, l_rows, l_src, l_miss = build(
    "llama",
    os.path.join(ROOT, "llama_dpo_1501", "data", "train.json"),
    os.path.join(ROOT, "llama_agent_pkg", "llama_cand_5482x5.jsonl"),
    [os.path.join(PKG, "scores_llama"), os.path.join(PKG, "scores_llama_missing")])
RES["llama"] = (l_order, l_rows, l_src, l_miss, dump("llama", l_order, l_rows, l_src))

# ---------- 统计 ----------
stats = {}
for n, (order, recs, srcmap, miss, _) in RES.items():
    print(f"{n}: 条件={len(order)} 行={len(recs)} 缺行={len(miss)} 来源={dict(collections.Counter(srcmap.values()))}")
    st = {"conds": len(order), "rows": len(recs), "missing": len(miss),
          "src": dict(collections.Counter(srcmap.values())), "dims": {}, "H": {}, "flags": {}}
    for d in DIMS:
        st["dims"][d] = dict(collections.Counter(str(r.get(d)) for r in recs))
    hs = collections.Counter()
    for recs_by_c in collections.defaultdict(list):
        pass
    byc = collections.defaultdict(list)
    for r in recs:
        byc[r["condition_id"]].append(r)
    for cid, rs in byc.items():
        hs[sum(1 for r in rs for d in DIMS if r.get(d) == 2)] += 1
    st["H_cand_rows"] = dict(sorted(hs.items(), key=lambda x: str(x[0])))
    fl = collections.Counter()
    for r in recs:
        for x in (r.get("flags") or []):
            fl[x] += 1
    st["flags"] = dict(fl)
    stats[n] = st

with open(os.path.join(OUT, "merged_stats.json"), "w", encoding="utf-8") as f:
    json.dump(stats, f, ensure_ascii=False, indent=2)
print("done ->", OUT)
