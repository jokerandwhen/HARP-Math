# -*- coding: utf-8 -*-
"""产物1：逐对台账骨架 + 复评分片输入（只读上游，不改任何文件）"""
import json, os, collections

ROOT = r"C:\path\to\HARP"
SUPP = os.path.join(ROOT, "dpo_supplement_20261203")
PKG = os.path.join(ROOT, "HARP_DPO补评任务包_20261204")
DATA = os.path.join(ROOT, "_harp_work", "HARP_偏好对构建包_2026-11-28", "01_数据")
OUT = os.path.join(PKG, "台账_逐对")
SHARD = os.path.join(OUT, "_rescore_input")
os.makedirs(SHARD, exist_ok=True)

PAIRS = {
    "qwen": os.path.join(SUPP, "harp_dpo_v1_1501.jsonl"),
    "granite": os.path.join(ROOT, "granite_pairs", "dpo_pairs_granite", "train.json"),
    "llama": os.path.join(ROOT, "llama_dpo_1501", "data", "train.json"),
}
POOLS = {
    "qwen": os.path.join(DATA, "候选池_27410.jsonl"),
    "granite": os.path.join(ROOT, "granite_eval100", "granite_sft_cand_5450x5.jsonl"),
    "llama": os.path.join(ROOT, "llama_agent_pkg", "llama_cand_5482x5.jsonl"),
}
DIMS = ["C", "K", "D", "R", "M", "S", "U"]
LV = {"L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}


def load_pairs(p):
    txt = open(p, encoding="utf-8").read().strip()
    return json.loads(txt) if txt.startswith("[") else [json.loads(l) for l in txt.splitlines() if l.strip()]


def text_of(v):
    return (v.get("value") if isinstance(v, dict) else (v or "")).strip()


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


def targeted(r, tobj):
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


# 元数据：prompt -> condition
meta, by_prompt = {}, {}
for line in open(os.path.join(DATA, "候选池_27410.jsonl"), encoding="utf-8"):
    if line.strip():
        r = json.loads(line)
        if r["condition_id"] not in meta:
            meta[r["condition_id"]] = r
            by_prompt.setdefault(r["prompt"].strip(), r["condition_id"])

merged = {}
for bb in PAIRS:
    m = {}
    for line in open(os.path.join(PKG, "merged_v2", "merged_%s_7505.jsonl" % bb), encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            m[(r["condition_id"], r["candidate_idx"])] = r
    merged[bb] = m

stats, ledger, payload = {}, {}, []
for bb in ("qwen", "granite", "llama"):
    pairs = load_pairs(PAIRS[bb])
    pool = collections.defaultdict(list)
    for line in open(POOLS[bb], encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            pool[r["condition_id"]].append(r)
    for c in pool.values():
        c.sort(key=lambda x: x["candidate_idx"])

    st = dict(pairs=len(pairs), prompt_matched=0, prompt_miss=0, rej_matched=0, rej_miss=0,
              idx_dist=collections.Counter(), chosen_in_pool=0, merged_missing=0,
              rej_idx_nonzero=0)
    rows = []
    for n, p in enumerate(pairs, 1):
        cid = by_prompt.get(p["conversations"][0]["value"].strip())
        if cid is None:
            st["prompt_miss"] += 1
            continue
        st["prompt_matched"] += 1
        tobj = meta[cid].get("targets") or {}
        rej, chosen = text_of(p.get("rejected")), text_of(p.get("chosen"))
        cands = pool.get(cid, [])
        ridx, ev = None, None
        for c in cands:
            if (c.get("raw_output") or "").strip() == rej:
                ridx = c["candidate_idx"]
                ev = "池 %s 同 condition 下 candidate_idx=%d 的 raw_output 与 pairs.rejected.value 逐字相等" % (
                    os.path.basename(POOLS[bb]), ridx)
                break
        if ridx is None:
            st["rej_miss"] += 1
            ev = "池内未找到逐字相等的候选（异常，需复核）"
        else:
            st["rej_matched"] += 1
            st["idx_dist"][ridx] += 1
            if ridx != 0:
                st["rej_idx_nonzero"] += 1
        hit = [c["candidate_idx"] for c in cands if (c.get("raw_output") or "").strip() == chosen]
        if hit:
            st["chosen_in_pool"] += 1
        mrow = merged[bb].get((cid, 0 if ridx is None else ridx))
        if mrow is None:
            st["merged_missing"] += 1
            continue
        td = targeted(mrow, tobj)
        H = sum(1 for x in DIMS if td[x] == 2)
        rows.append({
            "pair_id": "%s-%04d" % (bb, n),
            "backbone": bb,
            "condition_id": cid,
            "rejected_idx": ridx,
            "rejected_idx_evidence": ev,
            "chosen_idx": None,
            "chosen_idx_note": ("chosen 为修订稿、非池内候选：与池内 5 条 raw_output 均不逐字相等" if not hit
                                else "异常：chosen 与池内 candidate_idx=%s 逐字相等，需复核" % hit),
            "targets": {"question_type": tobj.get("question_type"), "K": tobj.get("K"),
                        "D": tobj.get("D"), "R": tobj.get("R"), "M": tobj.get("M")},
            "rejected_text": rej,
            "rejected_score": {"C": mrow.get("C"), "K": mrow.get("K"), "D": mrow.get("D"),
                               "D_actual": mrow.get("D_actual"), "R": mrow.get("R"), "M": mrow.get("M"),
                               "S": mrow.get("S"), "U": mrow.get("U"), "H": H,
                               "C_e": mrow.get("C_e"), "err": mrow.get("err"), "flags": mrow.get("flags") or [],
                               "score_source": "merged_v2\\merged_%s_7505.jsonl（行 condition_id+idx=%d）" % (bb, 0 if ridx is None else ridx)},
            "revision_text": chosen,
            "revision_provenance": "pairs 文件 chosen 字段；修订模型与调用参数未记录",
            "reviewer_id": None,
            "human_comment": None,
            "human_edit_before": None,
            "human_edit_after": None,
            "human_review_status": "未进行",
            "revision_rescore": None,
            "decision": "沿用原配对，未重选未重训",
            "training_ref": {"pairs_path": PAIRS[bb], "line_no": n},
            "checkpoint": "未记录",
            "date_note": "原始审核日期无记录；本台账为 2026-12-06 补充核验",
        })
        payload.append({
            "pair_id": "%s-%04d" % (bb, n), "backbone": bb, "condition_id": cid,
            "targets": {"question_type": tobj.get("question_type"), "K": tobj.get("K"),
                        "D": tobj.get("D"), "R": tobj.get("R"), "M": tobj.get("M")},
            "revision_text": chosen,
            "rejected_targeted": td, "rejected_H": H,
            "rejected_issue": (mrow.get("err") or "") + " ‖ C_e: " + (mrow.get("C_e") or ""),
            "rejected_flags": mrow.get("flags") or [],
        })
    st["idx_dist"] = dict(sorted(st["idx_dist"].items()))
    stats[bb] = st
    ledger[bb] = rows
    print(bb, st)

for bb in ("qwen", "granite", "llama"):
    with open(os.path.join(OUT, "ledger_%s_1501.jsonl" % bb), "w", encoding="utf-8", newline="") as f:
        for r in ledger[bb]:
            f.write(json.dumps(r, ensure_ascii=False) + "\r\n")
    print("ledger", bb, len(ledger[bb]))

# 5 路分片（总量 4503）：1:qwen 1-901 | 2:qwen 902-1501+granite 1-301 |
# 3: granite 302-1202 | 4: granite 1203-1501+llama 1-602 | 5: llama 603-1501
# 15 路分片，每片 300 条（前 14 片 300，末片余量）
cuts = [(i, min(i + 300, len(payload))) for i in range(0, len(payload), 300)]
for i, (a, b) in enumerate(cuts, 1):
    with open(os.path.join(SHARD, "shard_%d.jsonl" % i), "w", encoding="utf-8", newline="") as f:
        for r in payload[a:b]:
            f.write(json.dumps(r, ensure_ascii=False) + "\r\n")
    print("shard", i, b - a)

json.dump(stats, open(os.path.join(OUT, "_build_stats.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=2)
print("total payload", len(payload))
