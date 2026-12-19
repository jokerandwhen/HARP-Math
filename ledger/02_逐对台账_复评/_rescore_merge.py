# -*- coding: utf-8 -*-
"""合并复评分片 -> rescore_{bb}.jsonl（17 键）+ 回填台账 revision_rescore + 汇总统计"""
import json, os, glob, collections

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
OUT = os.path.join(PKG, "台账_逐对")
RES = os.path.join(OUT, "_rescore_out")
DIMS = ["C", "K", "D", "R", "M", "S", "U"]
LV = {"L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}
KEYS_REQ = ["condition_id", "candidate_idx", "C", "K", "D", "D_actual", "R", "M", "S", "U",
            "C_e", "err", "flags", "answer_ok", "analysis_ok", "fix_verified", "fix_evidence"]
ANS = {"正确", "错误", "缺失", "无法核验"}
ANA = {"正确", "有错", "缺失", "无法核验"}
FIX = {"已修复", "部分修复", "未修复", "引入新问题"}
FLAGS = {"generation_failure", "extraction_uncertain", "type_mismatch", "truncated",
         "extra_question", "extra_answer", "extra_analysis"}


def load_res():
    rows, dup = {}, 0
    for p in sorted(glob.glob(os.path.join(RES, "rescore_s*.jsonl"))):
        if os.path.basename(p).startswith("_"):
            continue
        for l in open(p, encoding="utf-8"):
            if not l.strip():
                continue
            r = json.loads(l)
            if r["pair_id"] in rows:
                dup += 1
            rows[r["pair_id"]] = r
    return rows, dup


def main():
    res, dup = load_res()
    print("rescore rows", len(res), "dup", dup)
    ledger = {}
    for bb in ("qwen", "granite", "llama"):
        rs = [json.loads(l) for l in open(os.path.join(OUT, "ledger_%s_1501.jsonl" % bb), encoding="utf-8") if l.strip()]
        ledger[bb] = rs

    stats = {}
    missing = []
    for bb in ("qwen", "granite", "llama"):
        by_cid = {}
        out_rows = []
        for r in ledger[bb]:
            o = res.get(r["pair_id"])
            if o is None:
                missing.append(r["pair_id"])
                continue
            tgt = r["targets"].get("D")
            da = o.get("D_actual")
            if da in LV and tgt in LV:
                diff = abs(LV[da] - LV[tgt])
                want = 2 if diff == 0 else (1 if diff == 1 else 0)
            else:
                want = None
            if o.get("D") != want:
                print("  D 修正", r["pair_id"], o.get("D"), "->", want)
            o["D"] = want
            o["candidate_idx"] = -1
            row13 = {k: o[k] for k in KEYS_REQ[:13]}
            row13.update({k: o[k] for k in KEYS_REQ[13:]})
            out_rows.append(row13)
            by_cid[r["condition_id"]] = o
            r["revision_rescore"] = {
                "C": o["C"], "K": o["K"], "D": o["D"], "D_actual": o["D_actual"], "R": o["R"],
                "M": o["M"], "S": o["S"], "U": o["U"], "C_e": o["C_e"], "err": o["err"],
                "flags": o["flags"], "answer_ok": o["answer_ok"], "analysis_ok": o["analysis_ok"],
                "fix_verified": o["fix_verified"], "fix_evidence": o["fix_evidence"],
                "rescore_source": "rescore_%s.jsonl（2026-12-06 复评）" % bb,
            }
        # 写 rescore_{bb}.jsonl
        p = os.path.join(OUT, "rescore_%s.jsonl" % bb)
        with open(p, "w", encoding="utf-8", newline="") as f:
            for r in out_rows:
                f.write(json.dumps({k: r[k] for k in KEYS_REQ}, ensure_ascii=False) + "\r\n")
        # 回写台账
        lp = os.path.join(OUT, "ledger_%s_1501.jsonl" % bb)
        with open(lp, "w", encoding="utf-8", newline="") as f:
            for r in ledger[bb]:
                f.write(json.dumps(r, ensure_ascii=False) + "\r\n")
        c0 = sum(1 for r in out_rows if r["C"] == 0)
        c2 = sum(1 for r in out_rows if r["C"] == 2)
        cn = sum(1 for r in out_rows if r["C"] is None)
        fx = collections.Counter(r["fix_verified"] for r in out_rows)
        an = collections.Counter(r["answer_ok"] for r in out_rows)
        al = collections.Counter(r["analysis_ok"] for r in out_rows)
        stats[bb] = dict(rows=len(out_rows), C0=c0, C2=c2, Cnull=cn,
                         fix=dict(fx), answer=dict(an), analysis=dict(al))
        print(bb, stats[bb])
    if missing:
        print("MISSING", len(missing), missing[:10])
    json.dump(stats, open(os.path.join(OUT, "_rescore_stats.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print("total", sum(s["rows"] for s in stats.values()))


if __name__ == "__main__":
    main()
