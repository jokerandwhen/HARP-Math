# -*- coding: utf-8 -*-
"""v2 下游：重建 selection（V1 规则，各骨干 own 条件集）+ 台账 v2 + 校验报告 verify_merged_v2.json"""
import json, os, csv, re, collections

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
ROOT = r"C:\path\to\HARP"
DATA = os.path.join(ROOT, "_harp_work", "HARP_偏好对构建包_2026-11-28", "01_数据")
MERGED_V2 = os.path.join(PKG, "merged_v2")
KEYS = ["condition_id", "candidate_idx", "C", "K", "D", "D_actual", "R", "M", "S", "U", "C_e", "err", "flags"]
DIMS = ["C", "K", "D", "R", "M", "S", "U"]
LV = {"L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}
BB = ["qwen", "granite", "llama"]

ANS = re.compile(r"答案|解析|所给解答|参考解答|解答|原文解析")
ERR = re.compile(r"错|不符|不对|矛盾|偏差|与.{0,6}不一致|实际为|应为|给出")
STEM = re.compile(r"题干|题面|题设|选项|待证|命题为假|无正确|多个正确|条件不足|小问|定义域|边界|退化")

def rows_of(bb):
    return [json.loads(l) for l in open(os.path.join(MERGED_V2, "merged_%s_7505.jsonl" % bb), encoding="utf-8") if l.strip()]

TARGETS = {}
for line in open(os.path.join(DATA, "候选池_27410.jsonl"), encoding="utf-8"):
    if line.strip():
        r = json.loads(line)
        TARGETS.setdefault(r["condition_id"], r.get("targets") or {})

# ---------- 1. 旧 selection 改名 ----------
for bb in ["granite", "llama"]:
    old = os.path.join(PKG, "%s_selection_1501.csv" % bb)
    if os.path.exists(old):
        new = os.path.join(PKG, "%s_selection_1501_旧中间产物_请勿使用.csv" % bb)
        if not os.path.exists(new):
            os.rename(old, new)
            print("renamed", os.path.basename(old), "->", os.path.basename(new))
        else:
            print("目标已存在，跳过改名", os.path.basename(old))

# ---------- 2. 重建 selection ----------
sel_stats = {}
for bb in BB:
    rows = rows_of(bb)
    byc = collections.defaultdict(list)
    for r in rows:
        byc[r["condition_id"]].append(r)
    sel, no_elig = [], []
    for cid in sorted(byc):
        els = {}
        for r in byc[cid]:
            d = {k: r.get(k) for k in DIMS}
            if all(d[x] is not None for x in DIMS) and any(d[x] in (0, 1) for x in DIMS):
                els[r["candidate_idx"]] = d
        if not els:
            no_elig.append(cid)
            sel.append({"condition_id": cid, "rejected_idx": "", "H": "", "n_eligible": 0,
                        **{k: "" for k in DIMS}, "D_actual": ""})
            continue
        hs = {i: sum(1 for x in DIMS if d[x] == 2) for i, d in els.items()}
        m = min(hs.values())
        best = min(i for i, h in hs.items() if h == m)
        d = els[best]
        sel.append({"condition_id": cid, "rejected_idx": best, "H": m, "n_eligible": len(els),
                    **{k: d[k] for k in DIMS},
                    "D_actual": next(r["D_actual"] for r in byc[cid] if r["candidate_idx"] == best)})
    out = os.path.join(PKG, "selection_%s_1501.csv" % bb)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["condition_id", "rejected_idx", "H", "n_eligible"] + DIMS + ["D_actual"])
        w.writeheader()
        w.writerows(sel)
    json.dump({"no_eligible": no_elig}, open(os.path.join(PKG, "selection_%s_no_eligible_v2.json" % bb), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    sel_stats[bb] = {"rows": len(sel), "selected": len(sel) - len(no_elig), "no_eligible": len(no_elig),
                     "H_dist": dict(sorted(collections.Counter(s["H"] for s in sel if s["H"] != "").items())),
                     "idx_dist": dict(sorted(collections.Counter(s["rejected_idx"] for s in sel if s["rejected_idx"] != "").items()))}
    print(bb, sel_stats[bb])

# ---------- 3. 台账 v2（沿用 v1 台账里 V1 已选中的 rejected_idx） ----------
audit_stats = {}
for bb in BB:
    v1 = os.path.join(PKG, "audit_%s_1501.csv" % bb)
    v1rows = list(csv.DictReader(open(v1, encoding="utf-8-sig")))
    rows = rows_of(bb)
    score = {(r["condition_id"], r["candidate_idx"]): r for r in rows}
    src = {}
    with open(os.path.join(MERGED_V2, "merged_%s_7505.csv" % bb), encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            src[(row["condition_id"], int(row["candidate_idx"]))] = row.get("score_src", "")
    byc = collections.defaultdict(dict)
    for r in rows:
        byc[r["condition_id"]][r["candidate_idx"]] = r
    out_rows, hmatch, diffs = [], 0, 0
    for a in v1rows:
        cid = a["condition_id"]
        idx = int(a["rejected_idx"])
        r = score.get((cid, idx))
        if not r:
            continue
        d = {k: r.get(k) for k in DIMS}
        H = sum(1 for x in DIMS if d[x] == 2)
        els = {i: {k: rr.get(k) for k in DIMS} for i, rr in byc[cid].items()
               if all(rr.get(k) is not None for k in DIMS) and any(rr.get(k) in (0, 1) for k in DIMS)}
        if els:
            hs = {i: sum(1 for x in DIMS if v[x] == 2) for i, v in els.items()}
            m = min(hs.values())
            best = min(i for i, h in hs.items() if h == m)
        else:
            best = None
        same = int(best == idx)
        hmatch += same
        if str(best) != (a["v1_best_idx"] if a["v1_best_idx"] != "" else "None"):
            diffs += 1
        out_rows.append({"condition_id": cid, "rejected_idx": idx, "H": H, **d,
                         "D_actual": r.get("D_actual"), "score_src": src.get((cid, idx), ""),
                         "v1_best_idx": "" if best is None else best, "same_as_v1": same})
    out = os.path.join(PKG, "audit_%s_1501_v2.csv" % bb)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader()
        w.writerows(out_rows)
    v1_same = sum(int(a["same_as_v1"]) for a in v1rows)
    audit_stats[bb] = {"rows": len(out_rows), "same_as_v1": hmatch,
                       "rate": round(100.0 * hmatch / len(out_rows), 1),
                       "v1_same": v1_same, "v1_rate": round(100.0 * v1_same / len(v1rows), 1),
                       "best_idx_diff_vs_v1": diffs}
    print(bb, audit_stats[bb])

# ---------- 4. 校验报告 ----------
report = {}
for bb in BB:
    p = os.path.join(MERGED_V2, "merged_%s_7505.jsonl" % bb)
    raw = open(p, "rb").read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    crlf = raw.count(b"\r\n")
    lf_only = raw.count(b"\n") - crlf
    rows = [json.loads(l) for l in raw.decode("utf-8").split("\r\n") if l.strip()]
    bad_key = bad_val = bad_d = dup = 0
    residual_d = 0
    ce_empty = 0
    seen = set()
    byc = collections.defaultdict(list)
    c0_only_ans = c0_ans_any = 0
    for r in rows:
        if list(r.keys()) != KEYS:
            bad_key += 1
        k = (r["condition_id"], r["candidate_idx"])
        if k in seen:
            dup += 1
        seen.add(k)
        byc[r["condition_id"]].append(r)
        if not (r.get("C_e") or "").strip():
            ce_empty += 1
        for d in DIMS:
            v = r.get(d)
            if d in ("C", "S", "U") and v not in (0, 2, None):
                bad_val += 1
            if d in ("K", "D", "R", "M") and v not in (0, 1, 2, None):
                bad_val += 1
        t = (TARGETS.get(r["condition_id"]) or {}).get("D")
        a = r.get("D_actual")
        if a in LV and t in LV:
            diff = abs(LV[a] - LV[t])
            exp = 2 if diff == 0 else (1 if diff == 1 else 0)
            if r.get("D") != exp:
                bad_d += 1
        elif r.get("D") is not None:
            # v1 遗留：D_actual 为 null 而 D 非空（本包只改 C，不修 D，仅登记）
            residual_d += 1
        if r.get("C") == 0:
            blob = (r.get("C_e") or "") + " ‖ " + (r.get("err") or "")
            if ANS.search(blob) and ERR.search(blob):
                c0_ans_any += 1
                if not STEM.search(r.get("C_e") or ""):
                    c0_only_ans += 1
    c0 = sum(1 for r in rows if r.get("C") == 0)
    five = sum(1 for c, rs in byc.items() if len(rs) == 5)
    v1rows = [json.loads(l) for l in open(os.path.join(PKG, "merged", "merged_%s_7505.jsonl" % bb), encoding="utf-8") if l.strip()]
    v1flags = {(r["condition_id"], r["candidate_idx"]): set(r.get("flags") or []) for r in v1rows}
    flags_removed = sum(1 for r in rows
                        if not v1flags.get((r["condition_id"], r["candidate_idx"]), set()) <= set(r.get("flags") or []))
    report[bb] = {"rows": len(rows), "conds": len(byc), "five_cand_conds": five,
                  "bom": bom, "crlf": crlf, "lf_only": lf_only, "dup": dup,
                  "bad_key": bad_key, "bad_val": bad_val, "bad_D": bad_d,
                  "d_residual_dactual_null": residual_d,
                  "flags_removed": flags_removed,
                  "ce_empty": ce_empty, "c0": c0,
                  "c0_ans_hit": c0_ans_any, "c0_only_answer_reason": c0_only_ans,
                  "null_dims": sum(1 for r in rows for d in DIMS if r.get(d) is None)}
    print(bb, {k: report[bb][k] for k in ["rows", "conds", "five_cand_conds", "bom", "crlf", "lf_only", "bad_key", "bad_val", "bad_D", "ce_empty", "c0", "c0_only_answer_reason"]})

json.dump({"merged": report, "selection": sel_stats, "audit": audit_stats},
          open(os.path.join(PKG, "verify_merged_v2.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("verify_merged_v2.json written")
