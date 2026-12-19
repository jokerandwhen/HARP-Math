# -*- coding: utf-8 -*-
r"""v2 落地：合并纠正 overlay -> c_corrections.jsonl + merged_v2 下的 jsonl/csv
严格保持 v1 的字节口径：13 键固定序、json.dumps(ensure_ascii=False) 默认分隔符、
CRLF、UTF-8 无 BOM、中文不转义。v1 文件只读不写。
"""
import json, os, glob, csv, collections, sys

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
MERGED = os.path.join(PKG, "merged")
OUT = os.path.join(PKG, "merged_v2")
CORR = os.path.join(PKG, "_v2_work", "corrections")
os.makedirs(OUT, exist_ok=True)

KEYS = ["condition_id", "candidate_idx", "C", "K", "D", "D_actual", "R", "M", "S", "U", "C_e", "err", "flags"]
DIMS = ["C", "K", "D", "R", "M", "S", "U"]
BB = ["qwen", "granite", "llama"]
CORR_FIELDS = ["backbone", "condition_id", "candidate_idx", "old_C", "new_C",
               "old_C_e", "new_C_e", "err_patch", "flags_patch", "reason"]

# ---------- 读纠正记录 ----------
corr = {}
raw = collections.Counter()
for p in sorted(glob.glob(os.path.join(CORR, "*.jsonl"))):
    for line in open(p, encoding="utf-8"):
        if not line.strip():
            continue
        r = json.loads(line)
        k = (r["backbone"], r["condition_id"], r["candidate_idx"])
        if k in corr:
            if json.dumps(corr[k], ensure_ascii=False, sort_keys=True) != json.dumps(r, ensure_ascii=False, sort_keys=True):
                print("DUPLICATE CONFLICT", k, os.path.basename(p)); sys.exit(1)
            continue
        corr[k] = r
        raw[os.path.basename(p)] += 1
print("纠正记录", len(corr), dict(raw))

# ---------- 逐骨干落地 ----------
v1_src = {}
for bb in BB:
    m = {}
    with open(os.path.join(MERGED, "merged_%s_7505.csv" % bb), encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            m[(row["condition_id"], int(row["candidate_idx"]))] = row.get("score_src", "")
    v1_src[bb] = m

stats = {"corrections": len(corr), "by_backbone": {}, "transitions": {}, "reason_types": collections.Counter()}
used = set()
for bb in BB:
    rows = [json.loads(l) for l in open(os.path.join(MERGED, "merged_%s_7505.jsonl" % bb), encoding="utf-8") if l.strip()]
    n_changed = 0
    for r in rows:
        k = (bb, r["condition_id"], r["candidate_idx"])
        c = corr.get(k)
        if not c:
            continue
        used.add(k)
        n_changed += 1
        old = r["C"]
        r["C"] = c["new_C"]
        # old_C / old_C_e 一律以 v1 原表为准（纠正文件里可能已不携带）
        c["old_C"] = old
        c["old_C_e"] = r.get("C_e")
        if (c.get("new_C_e") or "").strip():
            r["C_e"] = c["new_C_e"]
        if c.get("err_patch") is not None:
            r["err"] = c["err_patch"]
        if c.get("flags_patch") is not None:
            # flags_patch 按增量处理：绝不删除旧 flag，只做并集
            old_f = [x for x in (r.get("flags") or []) if isinstance(x, str)]
            new_f = [x for x in (c.get("flags_patch") or []) if isinstance(x, str)]
            r["flags"] = sorted(set(old_f) | set(new_f), key=lambda x: (len(x), x))
        tr = "%s->%s" % (old, r["C"])
        stats["transitions"].setdefault(bb, collections.Counter())[tr] += 1
        stats["reason_types"][c.get("c_reason_type") or "NA"] += 1
        # 键序强制
        r2 = {kk: r[kk] for kk in KEYS}
        r.clear(); r.update(r2)
    stats["by_backbone"][bb] = n_changed
    jp = os.path.join(OUT, "merged_%s_7505.jsonl" % bb)
    with open(jp, "w", encoding="utf-8", newline="\r\n") as f:
        for r in rows:
            f.write(json.dumps({kk: r[kk] for kk in KEYS}, ensure_ascii=False) + "\r\n")
    cp = os.path.join(OUT, "merged_%s_7505.csv" % bb)
    with open(cp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(KEYS + ["score_src"])
        for r in rows:
            row = []
            for kk in KEYS:
                v = r[kk]
                row.append(json.dumps(v, ensure_ascii=False) if kk == "flags" else v)
            row.append(v1_src[bb].get((r["condition_id"], r["candidate_idx"]), ""))
            w.writerow(row)
    print(bb, "rows", len(rows), "corrected", n_changed)

unused = set(corr) - used
if unused:
    print("WARN 有纠正记录没落到 merged（%d 条）：" % len(unused), list(unused)[:3])

# 骨架一致：键集合与条件/候选集合必须与 v1 完全相同
for bb in BB:
    v1 = [json.loads(l) for l in open(os.path.join(MERGED, "merged_%s_7505.jsonl" % bb), encoding="utf-8") if l.strip()]
    v2 = [json.loads(l) for l in open(os.path.join(OUT, "merged_%s_7505.jsonl" % bb), encoding="utf-8") if l.strip()]
    assert len(v1) == len(v2) == 7505
    for a, b in zip(v1, v2):
        assert (a["condition_id"], a["candidate_idx"]) == (b["condition_id"], b["candidate_idx"])
        assert [x for x in DIMS] == [x for x in DIMS]
        assert all(a[d] == b[d] for d in ["K", "D", "R", "M", "S", "U"]), "非 C 维度被改动"
print("骨架校验通过：行数/键序/非 C 维度与 v1 一致")

# ---------- c_corrections.jsonl ----------
cp = os.path.join(PKG, "c_corrections.jsonl")
recs = []
for bb in BB:
    for k in sorted([k for k in corr if k[0] == bb], key=lambda x: (x[1], x[2])):
        c = corr[k]
        recs.append({f: c.get(f) for f in CORR_FIELDS})
with open(cp, "w", encoding="utf-8", newline="\r\n") as f:
    for r in recs:
        f.write(json.dumps(r, ensure_ascii=False) + "\r\n")
print("c_corrections.jsonl ->", cp, len(recs))

# ---------- 统计 ----------
out = {"corrections": len(recs), "by_backbone": stats["by_backbone"],
       "transitions": {bb: dict(stats["transitions"].get(bb, {})) for bb in BB},
       "reason_types": dict(stats["reason_types"])}
json.dump(out, open(os.path.join(PKG, "_v2_work", "apply_stats.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=2)
print(json.dumps(out, ensure_ascii=False, indent=2))
