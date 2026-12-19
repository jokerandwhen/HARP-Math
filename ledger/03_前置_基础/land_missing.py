# -*- coding: utf-8 -*-
"""missing 队列判分落地器：校验 + 由 D_actual 重算 D + 固定字节格式写正式分片。

用法：
  python land_missing.py --check granite 021     # 单片自检（只读，不写）
  python land_missing.py --land granite          # 落地该骨干所有已就绪中间片
  python land_missing.py --land both
  python land_missing.py --verify                # 全量完整性校验
"""
import argparse
import glob
import json
import os
import sys

PKG = os.path.dirname(os.path.abspath(__file__))
QUEUE = {"granite": "queue_granite_missing", "llama": "queue_llama_missing"}
RAW = {"granite": os.path.join("judge_raw_missing", "granite"),
       "llama": os.path.join("judge_raw_missing", "llama")}
SCORES = {"granite": "scores_granite_missing", "llama": "scores_llama_missing"}

KEYS = ["condition_id", "candidate_idx", "C", "K", "D", "D_actual",
        "R", "M", "S", "U", "C_e", "err", "flags"]
DIMS02 = ["C", "S", "U"]
DIMS012 = ["K", "D", "R", "M"]
FLAGS = {"generation_failure", "extraction_uncertain", "type_mismatch",
         "truncated", "extra_question", "extra_answer", "extra_analysis"}
LV = {"L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}


def qpath(bb, chunk):
    return os.path.join(PKG, QUEUE[bb], "chunk_%03d.jsonl" % chunk)


def rpath(bb, chunk):
    return os.path.join(PKG, RAW[bb], "chunk_%03d.jsonl" % chunk)


def spath(bb, chunk):
    return os.path.join(PKG, SCORES[bb], "chunk_%03d.jsonl" % chunk)


def read_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


def recompute_d(d_actual, target_d):
    if d_actual in LV and target_d in LV:
        diff = abs(LV[d_actual] - LV[target_d])
        return 2 if diff == 0 else (1 if diff == 1 else 0)
    return None


def build(bb, chunk):
    """校验中间片并返回待写行；有问题抛 ValueError（信息里带行号）。"""
    q = read_jsonl(qpath(bb, chunk))
    raw = read_jsonl(rpath(bb, chunk))
    problems = []
    if len(raw) != len(q):
        problems.append("n=%d expected %d" % (len(raw), len(q)))
    n = min(len(q), len(raw))
    out = []
    for i in range(n):
        r, qr = raw[i], q[i]
        tag = "row%d" % (i + 1)
        for k in KEYS:
            if k not in r:
                problems.append("%s missing field %s" % (tag, k))
        if r.get("condition_id") != qr["condition_id"]:
            problems.append("%s key mismatch cid %r != %r" % (tag, r.get("condition_id"), qr["condition_id"]))
        if r.get("candidate_idx") != qr["candidate_idx"]:
            problems.append("%s key mismatch idx %r != %r" % (tag, r.get("candidate_idx"), qr["candidate_idx"]))
        for k in DIMS02:
            if r.get(k) not in (0, 2, None):
                problems.append("%s %s=%r illegal (only 0/2/null)" % (tag, k, r.get(k)))
        for k in DIMS012:
            if k == "D":
                continue
            if r.get(k) not in (0, 1, 2, None):
                problems.append("%s %s=%r illegal (only 0/1/2/null)" % (tag, k, r.get(k)))
        a = r.get("D_actual")
        if a not in LV and a is not None:
            problems.append("%s bad D_actual %r" % (tag, a))
        if r.get("D") not in (0, 1, 2, None):
            problems.append("%s D=%r illegal" % (tag, r.get("D")))
        fl = r.get("flags")
        if not isinstance(fl, list):
            problems.append("%s flags not list" % tag)
            fl = []
        for x in fl:
            if x not in FLAGS:
                problems.append("%s flags has unknown %r" % (tag, x))
        for k in ("C_e", "err"):
            if not isinstance(r.get(k), str):
                problems.append("%s %s not str" % (tag, k))
        if not (r.get("C_e") or "").strip():
            problems.append("%s C_e empty (C=%r)" % (tag, r.get("C")))
        if a is None and r.get("C") == 2:
            pass  # 允许：D 与 C 无关
        row = {"condition_id": r["condition_id"],
               "candidate_idx": r["candidate_idx"],
               "C": r["C"], "K": r["K"],
               "D": recompute_d(a, (qr.get("targets") or {}).get("D")),
               "D_actual": a,
               "R": r["R"], "M": r["M"], "S": r["S"], "U": r["U"],
               "C_e": r.get("C_e") or "", "err": r.get("err") or "",
               "flags": fl}
        out.append(row)
    if problems:
        raise ValueError("; ".join(problems[:12]) + (" ...(+%d)" % (len(problems) - 12) if len(problems) > 12 else ""))
    return out


def write_chunk(bb, chunk, rows):
    d = os.path.join(PKG, SCORES[bb])
    os.makedirs(d, exist_ok=True)
    body = "\r\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\r\n"
    tmp = spath(bb, chunk) + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(body)
    os.replace(tmp, spath(bb, chunk))


def land(bb, chunks=None, force=False):
    chunks = chunks or sorted(int(os.path.basename(p)[6:9])
                              for p in glob.glob(os.path.join(PKG, RAW[bb], "chunk_*.jsonl")))
    written = skipped = 0
    fails = []
    for c in chunks:
        if os.path.exists(spath(bb, c)) and not force:
            skipped += 1
            continue
        try:
            rows = build(bb, c)
        except Exception as e:
            fails.append((c, str(e)))
            continue
        write_chunk(bb, c, rows)
        written += 1
    total = sum(1 for _ in range(0))  # placeholder
    rows_total = 0
    for c in chunks:
        if os.path.exists(spath(bb, c)):
            rows_total += 1
    print("[%s] written=%d skipped_existing=%d failed=%d" % (bb, written, skipped, len(fails)))
    for c, msg in fails:
        print("   ! %s chunk_%03d %s" % (bb, c, msg))
    return fails


def check(bb, chunk):
    try:
        rows = build(bb, chunk)
    except Exception as e:
        print("FAIL %s/chunk_%03d : %s" % (bb, chunk, e))
        return 1
    done = " (already landed)" if os.path.exists(spath(bb, chunk)) else ""
    print("OK %s/chunk_%03d n=%d%s" % (bb, chunk, len(rows), done))
    return 0


def verify():
    ok = True
    for bb in ("granite", "llama"):
        qk = {}
        for f in sorted(glob.glob(os.path.join(PKG, QUEUE[bb], "chunk_*.jsonl"))):
            for r in read_jsonl(f):
                qk[(r["condition_id"], r["candidate_idx"])] = (r, f)
        rows = {}
        dup = bad = dbad = 0
        files = sorted(glob.glob(os.path.join(PKG, SCORES[bb], "chunk_*.jsonl")))
        nrows = 0
        for f in files:
            cno = int(os.path.basename(f)[6:9])
            baseline = (bb == "granite" and cno < 21)  # 用户既有 21 片，不参与本轮 C_e 约束
            for r in read_jsonl(f):
                nrows += 1
                k = (r["condition_id"], r["candidate_idx"])
                dup += k in rows
                rows[k] = r
                for d in DIMS02:
                    bad += r.get(d) not in (0, 2, None)
                for d in ("K", "R", "M"):
                    bad += r.get(d) not in (0, 1, 2, None)
                bad += r.get("D_actual") not in list(LV) + [None]
                if not baseline and not (r.get("C_e") or "").strip():
                    bad += 1
                for x in (r.get("flags") or []):
                    if x not in FLAGS:
                        bad += 1
                qr = qk.get(k)
                if qr is None:
                    continue
                exp = recompute_d(r.get("D_actual"), (qr[0].get("targets") or {}).get("D"))
                if r.get("D") != exp:
                    dbad += 1
        chars = sum(1 for r in qk) and len(qk)
        conds = len({k[0] for k in qk})
        sconds = len({k[0] for k in rows})
        print("[verify %s] files=%d rows=%d conditions=%d/%d queue=%d scored=%d dup=%d bad=%d D_mismatch=%d missing=%d extra=%d"
              % (bb, len(files), nrows, sconds, conds, len(qk), len(rows), dup, bad, dbad,
                 len(set(qk) - set(rows)), len(set(rows) - set(qk))))
        # 未知片号
        for k in set(rows) - set(qk):
            print("   ? extra %s" % (k,))
            break
        if len(files) != (183 if bb == "granite" else 109):
            ok = False
        if nrows != (5465 if bb == "granite" else 3255):
            ok = False
        if dup or bad or dbad or len(set(qk) - set(rows)) or len(set(rows) - set(qk)):
            ok = False
    print("VERIFY %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def parse_chunks(spec):
    out = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-")
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return sorted(set(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", nargs=2, metavar=("BB", "CHUNK"))
    ap.add_argument("--land")
    ap.add_argument("--chunks", help="限定片号，如 122-148,150")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的正式分片")
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args()
    if a.check:
        sys.exit(check(a.check[0], int(a.check[1])))
    if a.land:
        bbs = ["granite", "llama"] if a.land == "both" else [a.land]
        chunks = parse_chunks(a.chunks) if a.chunks else None
        nf = 0
        for bb in bbs:
            nf += len(land(bb, chunks, a.force))
        sys.exit(1 if nf else 0)
    if a.verify:
        sys.exit(verify())
    ap.print_help()


if __name__ == "__main__":
    main()
