# -*- coding: utf-8 -*-
"""产物1落盘后自检：三骨干台账行数/字段/证据完整性 + chosen 非池内候选复核"""
import json, os, glob, collections

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
OUT = os.path.join(PKG, "台账_逐对")
ROOT = r"C:\path\to\HARP"
DATA = os.path.join(ROOT, "_harp_work", "HARP_偏好对构建包_2026-11-28", "01_数据")
POOLS = {
    "qwen": os.path.join(DATA, "候选池_27410.jsonl"),
    "granite": os.path.join(ROOT, "granite_eval100", "granite_sft_cand_5450x5.jsonl"),
    "llama": os.path.join(ROOT, "llama_agent_pkg", "llama_cand_5482x5.jsonl"),
}
KEYS = ["pair_id", "backbone", "condition_id", "rejected_idx", "rejected_idx_evidence",
        "chosen_idx", "chosen_idx_note", "targets", "rejected_text", "rejected_score",
        "revision_text", "revision_provenance", "reviewer_id", "human_comment",
        "human_edit_before", "human_edit_after", "human_review_status", "revision_rescore",
        "decision", "training_ref", "checkpoint", "date_note"]

tot = collections.Counter()
err = []
for bb in ("qwen", "granite", "llama"):
    p = os.path.join(OUT, "ledger_%s_1501.jsonl" % bb)
    raw = open(p, "rb").read()
    if raw[:3] == b"\xef\xbb\xbf":
        err.append("%s 有 BOM" % bb)
    if raw.count(b"\r\n") != raw.count(b"\n") or b"\r\r\n" in raw:
        err.append("%s 非全 CRLF" % bb)
    rows = [json.loads(l) for l in raw.decode("utf-8").split("\r\n") if l.strip()]
    tot[bb] = len(rows)
    ids = [r["pair_id"] for r in rows]
    if len(set(ids)) != len(ids):
        err.append("%s pair_id 重复" % bb)
    if [r["pair_id"][:5] for r in rows[:1]] != [bb[:5]]:
        pass
    for r in rows:
        if list(r.keys()) != KEYS:
            err.append("%s %s 键不符" % (bb, r["pair_id"])); break
        if r["rejected_idx"] != 0:
            err.append("%s %s rejected_idx=%r" % (bb, r["pair_id"], r["rejected_idx"]))
        if r["chosen_idx"] is not None:
            err.append("%s %s chosen_idx 应为 null" % (bb, r["pair_id"]))
        if r["human_review_status"] != "未进行" or any(
                r[k] is not None for k in ("reviewer_id", "human_comment", "human_edit_before", "human_edit_after")):
            err.append("%s %s 人工审核字段不符" % (bb, r["pair_id"]))
        if not r["rejected_text"].strip() or not r["revision_text"].strip():
            err.append("%s %s 文本为空" % (bb, r["pair_id"]))
        if r["revision_rescore"] is not None:
            v = r["revision_rescore"]
            VK = ["C", "K", "D", "D_actual", "R", "M", "S", "U", "C_e", "err", "flags",
                  "answer_ok", "analysis_ok", "fix_verified", "fix_evidence", "rescore_source"]
            if list(v.keys()) != VK:
                err.append("%s %s 复评键不符" % (bb, r["pair_id"]))
            if v.get("answer_ok") not in ("正确", "错误", "缺失", "无法核验"):
                err.append("%s %s answer_ok=%r" % (bb, r["pair_id"], v.get("answer_ok")))
            if v.get("analysis_ok") not in ("正确", "有错", "缺失", "无法核验"):
                err.append("%s %s analysis_ok=%r" % (bb, r["pair_id"], v.get("analysis_ok")))
            if v.get("fix_verified") not in ("已修复", "部分修复", "未修复", "引入新问题"):
                err.append("%s %s fix_verified=%r" % (bb, r["pair_id"], v.get("fix_verified")))
            if not str(v.get("fix_evidence") or "").strip():
                err.append("%s %s fix_evidence 为空" % (bb, r["pair_id"]))
            da, tg = v.get("D_actual"), r["targets"].get("D")
            lv = {"L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}
            if da in lv and tg in lv:
                diff = abs(lv[da] - lv[tg])
                if v.get("D") != (2 if diff == 0 else (1 if diff == 1 else 0)):
                    err.append("%s %s D 与公式不符 D=%r da=%s tgt=%s" % (bb, r["pair_id"], v.get("D"), da, tg))
            else:
                err.append("%s %s D 档无法复算 da=%r tgt=%r" % (bb, r["pair_id"], da, tg))
        sc = r["rejected_score"]
        for k in ("C", "K", "D", "D_actual", "R", "M", "S", "U", "H", "C_e", "err", "flags", "score_source"):
            if k not in sc:
                err.append("%s %s rejected_score 缺键 %s" % (bb, r["pair_id"], k))
        if sc.get("H") is None:
            err.append("%s %s H 为 null" % (bb, r["pair_id"]))
        if "未记录" not in r["checkpoint"] or "未记录" not in r["revision_provenance"]:
            err.append("%s %s provenance/checkpoint 措辞" % (bb, r["pair_id"]))
        if "2026-12-06" not in r["date_note"]:
            err.append("%s %s date_note" % (bb, r["pair_id"]))

print("rows", dict(tot), "errors", len(err))
for e in err[:20]:
    print("  -", e)

# chosen 非池内候选：对每条 pair 的 chosen 文本做池内全文比对（独立复核，不依赖构建时结果）
for bb in ("qwen", "granite", "llama"):
    rows = [json.loads(l) for l in open(os.path.join(OUT, "ledger_%s_1501.jsonl" % bb),
                                        encoding="utf-8") if l.strip()]
    need = {r["condition_id"] for r in rows}
    pool = collections.defaultdict(set)
    for line in open(POOLS[bb], encoding="utf-8"):
        if line.strip():
            c = json.loads(line)
            if c["condition_id"] in need:
                pool[c["condition_id"]].add((c.get("raw_output") or "").strip())
    hit = sum(1 for r in rows if r["revision_text"].strip() in pool.get(r["condition_id"], set()))
    rej_ok = sum(1 for r in rows if r["rejected_text"].strip() in pool.get(r["condition_id"], set()))
    print("%s chosen 命中池内=%d / %d；rejected 命中池内=%d / %d" % (bb, hit, len(rows), rej_ok, len(rows)))
