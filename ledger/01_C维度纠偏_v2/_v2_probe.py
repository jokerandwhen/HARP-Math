# -*- coding: utf-8 -*-
"""v2 探查：定位 C 口径可疑行、统计、并核实能否拿到原文（题干+候选）以重判"""
import json, os, glob, re, collections

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
ROOT = r"C:\path\to\HARP"
DATA = os.path.join(ROOT, "_harp_work", "HARP_偏好对构建包_2026-11-28", "01_数据")
SUPP = os.path.join(ROOT, "dpo_supplement_20261203")
MERGED = os.path.join(PKG, "merged")
NAMES = ["qwen", "granite", "llama"]

ANS = re.compile(r"答案|解析|所给解答|参考解答")
ERR = re.compile(r"错|不符|矛盾|不对|偏差|应为")

QUEUE_DIRS = ["queue", "queue_granite", "queue_llama", "queue_granite_missing",
              "queue_llama_missing", "queue_granite_own", "queue_llama_own"]

def load_jsonl(p):
    out = []
    for line in open(p, encoding="utf-8"):
        if line.strip():
            out.append(json.loads(line))
    return out

rows = {}
for n in NAMES:
    rows[n] = load_jsonl(os.path.join(MERGED, "merged_%s_7505.jsonl" % n))

print("== merged 行数/空C_e/C=0 ==")
for n in NAMES:
    rs = rows[n]
    c0 = [r for r in rs if r.get("C") == 0]
    empty = [r for r in rs if not (r.get("C_e") or "").strip()]
    print(n, "rows", len(rs), "c0", len(c0), "ce_empty", len(empty))

print("\n== 队列目录 ==")
for d in QUEUE_DIRS:
    p = os.path.join(PKG, d)
    fs = glob.glob(os.path.join(p, "chunk_*.jsonl"))
    nl = 0
    for f in fs:
        nl += sum(1 for l in open(f, encoding="utf-8") if l.strip())
    print(d, "files", len(fs), "lines", nl)

# 文本索引
idx = {}
for d in QUEUE_DIRS:
    for f in glob.glob(os.path.join(PKG, d, "chunk_*.jsonl")):
        for line in open(f, encoding="utf-8"):
            if not line.strip():
                continue
            r = json.loads(line)
            k = (r.get("condition_id"), r.get("candidate_idx"))
            if k not in idx:
                idx[k] = (d, r)
print("\nqueue index size", len(idx))

# 历史文件是否带原文
for fn in ["已判_DeepSeek_2270.jsonl", "已筛_qwenflash_12257.jsonl"]:
    p = os.path.join(DATA, fn)
    if not os.path.exists(p):
        print("MISSING", p); continue
    r = json.loads(open(p, encoding="utf-8").readline())
    print(fn, "keys:", list(r.keys()))

print("\n== 可疑行 & 文本覆盖 ==")
for n in NAMES:
    rs = rows[n]
    susp = [r for r in rs if r.get("C") == 0 and ANS.search((r.get("C_e") or "") + " " + (r.get("err") or "")) and ERR.search((r.get("C_e") or "") + " " + (r.get("err") or ""))]
    cov = sum(1 for r in susp if (r["condition_id"], r["candidate_idx"]) in idx)
    print(n, "susp", len(susp), "text_cov", cov, "miss", len(susp) - cov)
    # 按来源目录
    cc = collections.Counter(idx.get((r["condition_id"], r["candidate_idx"]), ("NONE",))[0] for r in susp)
    print("   src", dict(cc))
    # 空 C_e 覆盖
    empty = [r for r in rs if not (r.get("C_e") or "").strip()]
    ecov = sum(1 for r in empty if (r["condition_id"], r["candidate_idx"]) in idx)
    print("   ce_empty", len(empty), "text_cov", ecov)
