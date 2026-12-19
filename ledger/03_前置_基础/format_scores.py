# -*- coding: utf-8 -*-
"""把 judge_raw/ 的中间判分结果格式化落地到 scores_granite/ scores_llama/。

- 由代码按 |D_actual - targets.D| 确定性换算 D，不接受模型自填
- 键序固定 condition_id,candidate_idx,C,K,D,D_actual,R,M,S,U,C_e,err,flags
- json.dumps(obj, ensure_ascii=False) 默认分隔符（冒号后带空格），中文不转义
- 行尾 CRLF，文件末尾有换行
- 已存在的 scores 片直接跳过，绝不覆盖
"""
import argparse
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
BB = {
    "granite": ("queue_granite", "scores_granite"),
    "llama": ("queue_llama", "scores_llama"),
}
KEY_ORDER = ["condition_id", "candidate_idx", "C", "K", "D", "D_actual",
             "R", "M", "S", "U", "C_e", "err", "flags"]
LV = {"L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}
FLAGS = {"type_mismatch", "extraction_uncertain", "extra_question", "extra_analysis",
         "extra_answer", "truncated", "generation_failure"}
LENIENT_WARN = []


def load_jsonl(path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for ln, line in enumerate(f, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except Exception as e:
                    raise ValueError("%s line %d bad json: %s" % (path, ln, e))
    return rows


def recompute_d(d_actual, tgt_d):
    if d_actual not in LV or tgt_d not in LV:
        return None
    diff = abs(LV[d_actual] - LV[tgt_d])
    return 2 if diff == 0 else (1 if diff == 1 else 0)


def check_row(obj, i, where, lenient_err=False):
    errs = []
    for k in ["condition_id", "candidate_idx", "C", "K", "D_actual", "R", "M", "S", "U", "C_e", "err", "flags"]:
        if k not in obj:
            errs.append("%s row%d missing %s" % (where, i, k))
    if errs:
        return errs
    for k in ("C", "S", "U"):
        if obj[k] not in (0, 2, None):
            errs.append("%s row%d %s=%r illegal" % (where, i, k, obj[k]))
    for k in ("K", "R", "M"):
        if obj[k] not in (0, 1, 2, None):
            errs.append("%s row%d %s=%r illegal" % (where, i, k, obj[k]))
    if obj["D_actual"] not in ("L1", "L2", "L3", "L4", "L5", None):
        errs.append("%s row%d D_actual=%r illegal" % (where, i, obj["D_actual"]))
    if not isinstance(obj["flags"], list):
        errs.append("%s row%d flags not list" % (where, i))
    else:
        bad = [f for f in obj["flags"] if f not in FLAGS]
        if bad:
            errs.append("%s row%d flags has unknown %r" % (where, i, bad))
    if not isinstance(obj["C_e"], str):
        errs.append("%s row%d C_e not str" % (where, i))
    if not isinstance(obj["err"], str):
        errs.append("%s row%d err not str" % (where, i))
    elif obj["err"] and not obj["err"].rstrip().endswith("；"):
        msg = "%s row%d err not ending with ；" % (where, i)
        if lenient_err:
            LENIENT_WARN.append(msg)
        else:
            errs.append(msg)
    return errs


def build_rows(queue_rows, raw_rows, where, lenient_err=False):
    """按队列顺序对齐中间结果，返回 (rows, errors)"""
    errs = []
    idx = {}
    for r in raw_rows:
        key = (r.get("condition_id"), r.get("candidate_idx"))
        if key in idx:
            errs.append("%s duplicate %s" % (where, key))
        idx[key] = r
    out = []
    for i, q in enumerate(queue_rows):
        key = (q["condition_id"], q["candidate_idx"])
        r = idx.get(key)
        if r is None:
            errs.append("%s missing %s" % (where, key))
            continue
        e = check_row(r, i, where, lenient_err)
        if e:
            errs.extend(e)
            continue
        row = {
            "condition_id": r["condition_id"],
            "candidate_idx": r["candidate_idx"],
            "C": r["C"], "K": r["K"],
            "D": recompute_d(r["D_actual"], (q.get("targets") or {}).get("D")),
            "D_actual": r["D_actual"],
            "R": r["R"], "M": r["M"], "S": r["S"], "U": r["U"],
            "C_e": r["C_e"], "err": r["err"], "flags": list(r["flags"]),
        }
        out.append(row)
    return out, errs


def write_scores(path, rows):
    text = "".join(json.dumps(r, ensure_ascii=False) + "\r\n" for r in rows)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return len(text.encode("utf-8"))


def do_backbone(bb, only=None, check_only=False, lenient_err=False):
    qdir, sdir = BB[bb]
    qdir = os.path.join(BASE, qdir)
    sdir = os.path.join(BASE, sdir)
    rdir = os.path.join(BASE, "judge_raw", bb)
    os.makedirs(sdir, exist_ok=True)
    chunks = sorted(int(f[6:9]) for f in os.listdir(qdir) if f.startswith("chunk_") and f.endswith(".jsonl"))
    if only:
        chunks = [c for c in chunks if c in only]
    done = skip = fail = 0
    total_rows = 0
    problems = []
    for ci in chunks:
        name = "chunk_%03d" % ci
        qf = os.path.join(qdir, name + ".jsonl")
        sf = os.path.join(sdir, name + ".jsonl")
        rf = os.path.join(rdir, name + ".jsonl")
        if os.path.exists(sf):
            skip += 1
            continue
        if not os.path.exists(rf):
            problems.append("%s %s no-raw" % (bb, name))
            fail += 1
            continue
        qrows = load_jsonl(qf)
        rrows = load_jsonl(rf)
        rows, errs = build_rows(qrows, rrows, bb + "/" + name, lenient_err)
        if errs:
            problems.extend(errs[:5])
            fail += 1
            continue
        if len(rows) != len(qrows):
            problems.append("%s %s rowcount %d != %d" % (bb, name, len(rows), len(qrows)))
            fail += 1
            continue
        if check_only:
            done += 1
            total_rows += len(rows)
            continue
        write_scores(sf, rows)
        done += 1
        total_rows += len(rows)
    print("[%s] written=%d skipped_existing=%d failed=%d rows=%d" % (bb, done, skip, fail, total_rows))
    for p in problems[:40]:
        print("   !", p)
    if len(problems) > 40:
        print("   ... %d more" % (len(problems) - 40))
    return done, skip, fail, total_rows


def verify(bb):
    """完整性校验：无缺无重、键序、CRLF、无 _i、13 键"""
    qdir, sdir = BB[bb]
    qdir = os.path.join(BASE, qdir)
    sdir = os.path.join(BASE, sdir)
    qn = {}
    for f in os.listdir(qdir):
        if f.startswith("chunk_") and f.endswith(".jsonl"):
            qn[int(f[6:9])] = load_jsonl(os.path.join(qdir, f))
    sn = {}
    if os.path.isdir(sdir):
        for f in os.listdir(sdir):
            if f.startswith("chunk_") and f.endswith(".jsonl"):
                sn[int(f[6:9])] = os.path.join(sdir, f)
    bad = []
    total = 0
    for ci in sorted(qn):
        if ci not in sn:
            bad.append("missing chunk_%03d" % ci)
            continue
        raw = open(sn[ci], "rb").read()
        if raw and not raw.endswith(b"\r\n"):
            bad.append("chunk_%03d no trailing CRLF" % ci)
        if raw.count(b"\n") != raw.count(b"\r\n"):
            bad.append("chunk_%03d has bare LF (%d/%d)" % (ci, raw.count(b"\n"), raw.count(b"\r\n")))
        lines = raw.decode("utf-8").split("\r\n")
        if lines and lines[-1] == "":
            lines = lines[:-1]
        q = qn[ci]
        if len(lines) != len(q):
            bad.append("chunk_%03d lines %d != queue %d" % (ci, len(lines), len(q)))
        for i, ln in enumerate(lines):
            o = json.loads(ln)
            if list(o.keys()) != KEY_ORDER:
                bad.append("chunk_%03d row%d keyorder %s" % (ci, i, list(o.keys())))
                break
            if "_i" in o:
                bad.append("chunk_%03d row%d has _i" % (ci, i))
                break
            if (o["condition_id"], o["candidate_idx"]) != (q[i]["condition_id"], q[i]["candidate_idx"]):
                bad.append("chunk_%03d row%d key mismatch" % (ci, i))
                break
            if ln != json.dumps(o, ensure_ascii=False):
                bad.append("chunk_%03d row%d serialization not canonical (spaces?)" % (ci, i))
                break
            total += 1
    print("[verify %s] chunks=%d/%d rows=%d issues=%d" % (bb, len(sn), len(qn), total, len(bad)))
    for b in bad[:120]:
        print("   !", b)
    return total, bad


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--backbone", choices=["granite", "llama", "both"], default="both")
    ap.add_argument("--chunks", default="")
    ap.add_argument("--check", action="store_true", help="只校验不写盘")
    ap.add_argument("--verify", action="store_true", help="校验已落盘目录完整性")
    ap.add_argument("--lenient-err", action="store_true",
                    help="仅用于 9 个 partial 片：历史预置行的 err 缺结尾「；」，放行并计数")
    a = ap.parse_args()
    bbs = ["granite", "llama"] if a.backbone == "both" else [a.backbone]
    only = set(int(x) for x in a.chunks.split(",") if x.strip()) if a.chunks else None
    if a.verify:
        for b in bbs:
            verify(b)
    else:
        for b in bbs:
            do_backbone(b, only=only, check_only=a.check, lenient_err=a.lenient_err)
    if LENIENT_WARN:
        print("   [lenient-err] 放行 %d 行历史预置行（err 缺结尾「；」，未改动原文）" % len(LENIENT_WARN))
