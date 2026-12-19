# -*- coding: utf-8 -*-
"""复评分片自检：python _rescore_check.py --shard in.jsonl --out out.jsonl"""
import json, sys, argparse, os

KEYS = ["condition_id", "candidate_idx", "C", "K", "D", "D_actual", "R", "M", "S", "U",
        "C_e", "err", "flags", "answer_ok", "analysis_ok", "fix_verified", "fix_evidence",
        "pair_id", "backbone"]
DIMS = ["C", "K", "D", "R", "M", "S", "U"]
LV = {"L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}
ANS = {"正确", "错误", "缺失", "无法核验"}
ANA = {"正确", "有错", "缺失", "无法核验"}
FIX = {"已修复", "部分修复", "未修复", "引入新问题"}
FLAGS = {"generation_failure", "extraction_uncertain", "type_mismatch", "truncated",
         "extra_question", "extra_answer", "extra_analysis"}


def read(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    ins = read(a.shard)
    if not os.path.exists(a.out):
        print("ERR 输出文件不存在"); sys.exit(1)
    outs = read(a.out)
    err = []
    if len(outs) != len(ins):
        err.append("行数不一致 in=%d out=%d" % (len(ins), len(outs)))
    raw = open(a.out, "rb").read()
    if raw[:3] == b"\xef\xbb\xbf":
        err.append("有 BOM")
    if raw.count(b"\r\n") != raw.count(b"\n"):
        err.append("不是全 CRLF（CRLF=%d LF=%d）" % (raw.count(b"\r\n"), raw.count(b"\n")))
    by_tag = {o.get("pair_id"): o for o in outs}
    for i, r in enumerate(ins):
        o = by_tag.get(r["pair_id"])
        if o is None:
            err.append("缺 %s" % r["pair_id"]); continue
        if list(o.keys()) != KEYS:
            err.append("%s 键序/键名不符: %s" % (r["pair_id"], list(o.keys()))); continue
        if o["condition_id"] != r["condition_id"]:
            err.append("%s condition_id 不符" % r["pair_id"])
        if o["candidate_idx"] != -1:
            err.append("%s candidate_idx 应为 -1" % r["pair_id"])
        for d in DIMS:
            if o[d] not in (0, 1, 2, None):
                err.append("%s %s=%r 越界" % (r["pair_id"], d, o[d]))
        tgt = r["targets"].get("D")
        da = o.get("D_actual")
        if da is not None and da not in LV:
            err.append("%s D_actual=%r 非法" % (r["pair_id"], da))
        if da in LV and tgt in LV:
            diff = abs(LV[da] - LV[tgt])
            want = 2 if diff == 0 else (1 if diff == 1 else 0)
            if o["D"] != want:
                err.append("%s D 应=%d（%s vs %s）得 %r" % (r["pair_id"], want, da, tgt, o["D"]))
        if o.get("answer_ok") not in ANS:
            err.append("%s answer_ok=%r" % (r["pair_id"], o.get("answer_ok")))
        if o.get("analysis_ok") not in ANA:
            err.append("%s analysis_ok=%r" % (r["pair_id"], o.get("analysis_ok")))
        if o.get("fix_verified") not in FIX:
            err.append("%s fix_verified=%r" % (r["pair_id"], o.get("fix_verified")))
        if not (o.get("fix_evidence") or "").strip():
            err.append("%s fix_evidence 为空" % r["pair_id"])
        if not (o.get("C_e") or "").strip():
            err.append("%s C_e 为空" % r["pair_id"])
        fl = o.get("flags")
        if not isinstance(fl, list) or any(x not in FLAGS for x in fl):
            err.append("%s flags 非法 %r" % (r["pair_id"], fl))
        if o["C"] == 0:
            ce = (o.get("C_e") or "")
            if all(k not in ce for k in ("题干", "题设", "选项", "待证", "命题", "无正确", "多个正确")):
                err.append("%s C=0 但 C_e 无题干层面依据" % r["pair_id"])
    if err:
        print("FAIL %d" % len(err))
        for e in err[:40]:
            print("  -", e)
        sys.exit(2)
    print("OK n=%d" % len(outs))


if __name__ == "__main__":
    main()
