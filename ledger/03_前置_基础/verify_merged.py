# -*- coding: utf-8 -*-
"""校验合并表：键序/CRLF/BOM/重复/每条件5候选/取值域/D 与 targets 换算一致性"""
import json, os, glob, collections

ROOT = r"C:\path\to\HARP"
PKG = os.path.join(ROOT, "HARP_DPO补评任务包_20261204")
DATA = os.path.join(ROOT, "_harp_work", "HARP_偏好对构建包_2026-11-28", "01_数据")
SUPP = os.path.join(ROOT, "dpo_supplement_20261203")
MERGED = os.path.join(PKG, "merged")
KEYS = ["condition_id", "candidate_idx", "C", "K", "D", "D_actual", "R", "M", "S", "U", "C_e", "err", "flags"]
DIMS = ["C", "K", "D", "R", "M", "S", "U"]
LV = {"L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}


def load_pairs(p):
    t = open(p, encoding="utf-8").read().strip()
    return json.loads(t) if t.startswith("[") else [json.loads(l) for l in t.splitlines() if l.strip()]


def meta_by_prompt():
    m = {}
    for line in open(os.path.join(DATA, "候选池_27410.jsonl"), encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            m.setdefault(r["prompt"].strip(), r)
    return m


META = meta_by_prompt()


def targets_of(pairs_path, pool_path):
    """backbone cid -> targets（经 prompt → Qwen 条件 → targets）"""
    pool = {}
    for line in open(pool_path, encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            pool.setdefault(r["prompt"].strip(), r["condition_id"])
    out = {}
    for p in load_pairs(pairs_path):
        pr = p["conversations"][0]["value"].strip()
        cid = pool.get(pr)
        if cid and pr in META:
            out[cid] = (META[pr].get("targets") or {})
    return out


SPECS = {
    "qwen": (os.path.join(SUPP, "harp_dpo_v1_1501.jsonl"), os.path.join(DATA, "候选池_27410.jsonl")),
    "granite": (os.path.join(ROOT, "granite_pairs", "dpo_pairs_granite", "train.json"),
                os.path.join(ROOT, "granite_eval100", "granite_sft_cand_5450x5.jsonl")),
    "llama": (os.path.join(ROOT, "llama_dpo_1501", "data", "train.json"),
              os.path.join(ROOT, "llama_agent_pkg", "llama_cand_5482x5.jsonl")),
}

report = {}
for name, (pp, cp) in SPECS.items():
    path = os.path.join(MERGED, "merged_%s_7505.jsonl" % name)
    raw = open(path, "rb").read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    crlf = raw.count(b"\r\n")
    lf_only = raw.count(b"\n") - crlf
    lines = raw.decode("utf-8").split("\r\n")
    lines = [l for l in lines if l.strip()]
    tg = targets_of(pp, cp)
    bad_key = bad_val = bad_d = 0
    seen = set()
    byc = collections.defaultdict(list)
    dimcnt = {d: collections.Counter() for d in DIMS}
    src_null = 0
    for line in lines:
        r = json.loads(line)
        if list(r.keys()) != KEYS:
            bad_key += 1
        k = (r["condition_id"], r["candidate_idx"])
        if k in seen:
            src_null += 1
        seen.add(k)
        byc[r["condition_id"]].append(r)
        for d in DIMS:
            v = r.get(d)
            dimcnt[d][str(v)] += 1
            if d in ("C", "S", "U") and v not in (0, 2, None):
                bad_val += 1
            if d in ("K", "D", "R", "M") and v not in (0, 1, 2, None):
                bad_val += 1
        # D 换算
        t = tg.get(r["condition_id"], {}).get("D")
        a = r.get("D_actual")
        if r.get("D") is not None and a in LV and t in LV:
            diff = abs(LV[a] - LV[t])
            exp = 2 if diff == 0 else (1 if diff == 1 else 0)
            if exp != r["D"]:
                bad_d += 1
    five = sum(1 for c, rs in byc.items() if len(rs) == 5)
    nulldim = sum(1 for l in lines for d in DIMS if json.loads(l).get(d) is None)
    report[name] = {
        "rows": len(lines), "conds": len(byc), "five_cand_conds": five,
        "bom": bom, "crlf": crlf, "lf_only": lf_only, "dup": src_null,
        "bad_key": bad_key, "bad_val": bad_val, "bad_D": bad_d, "null_dims": nulldim,
    }
    print(f"{name}: rows={len(lines)} conds={len(byc)} 5候选齐全={five} BOM={bom} CRLF={crlf} 纯LF={lf_only} "
          f"dup={src_null} 键序错={bad_key} 越界值={bad_val} D换算不一致={bad_d} 空维={nulldim}")

json.dump(report, open(os.path.join(MERGED, "verify_merged.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=2)
