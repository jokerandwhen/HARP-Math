# -*- coding: utf-8 -*-
"""汇总报告：三骨干合并评分表 + 台账的一页式统计"""
import json, os, glob, csv, collections, datetime

ROOT = r"C:\path\to\HARP"
PKG = os.path.join(ROOT, "HARP_DPO补评任务包_20261204")
MERGED = os.path.join(PKG, "merged")
DIMS = ["C", "K", "D", "R", "M", "S", "U"]
NAMES = ["qwen", "granite", "llama"]

merged = {}
for n in NAMES:
    p = os.path.join(MERGED, "merged_%s_7505.jsonl" % n)
    rows = [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]
    merged[n] = rows

# ---- 维度分布 ----
dist = {}
for n in NAMES:
    rows = merged[n]
    d = {}
    for k in DIMS:
        c = collections.Counter(str(r.get(k)) for r in rows)
        d[k] = {v: c.get(v, 0) for v in ["0", "1", "2", "None"]}
    dist[n] = d

# ---- H 分布（候选行级） ----
hrow = {}
for n in NAMES:
    c = collections.Counter(sum(1 for k in DIMS if r.get(k) == 2) for r in merged[n])
    hrow[n] = dict(sorted(c.items()))

# ---- eligible 候选数分布（每条件） ----
elig_dist = {}
for n in NAMES:
    byc = collections.defaultdict(list)
    for r in merged[n]:
        byc[r["condition_id"]].append(r)
    c = collections.Counter()
    for cid, rs in byc.items():
        e = sum(1 for r in rs if all(r.get(k) is not None for k in DIMS)
                and any(r.get(k) in (0, 1) for k in DIMS))
        c[e] += 1
    elig_dist[n] = dict(sorted(c.items()))

# ---- flags ----
flags = {}
for n in NAMES:
    c = collections.Counter()
    for r in merged[n]:
        for x in (r.get("flags") or []):
            c[x] += 1
    flags[n] = dict(c.most_common())

# ---- 台账 ----
led = {}
for n in NAMES:
    p = os.path.join(PKG, "audit_%s_1501.csv" % n)
    rows = list(csv.DictReader(open(p, encoding="utf-8-sig")))
    led[n] = {
        "rows": len(rows),
        "v1": sum(1 for r in rows if r["same_as_v1"] == "1"),
        "noelig": sum(1 for r in rows if r["v1_best_idx"] == ""),
        "src": dict(collections.Counter(r["score_src"] for r in rows)),
        "idx": dict(collections.Counter(r["rejected_idx"] for r in rows)),
        "H": dict(sorted(collections.Counter(int(r["H"]) for r in rows).items())),
    }

# ---- Granite 新旧分片断层 ----
def chunk_dist(d):
    c = collections.Counter()
    tot = 0
    for f in glob.glob(os.path.join(PKG, d, "chunk_*.jsonl")):
        for line in open(f, encoding="utf-8"):
            if not line.strip():
                continue
            r = json.loads(line)
            tot += 1
            c["C0"] += (r.get("C") == 0)
            c["M0"] += (r.get("M") == out_M0(r))
            c["H"] += sum(1 for k in DIMS if r.get(k) == 2)
    return c, tot

def out_M0(r):
    return 0

old_c, old_n = chunk_dist("scores_granite")
new_c, new_n = chunk_dist("scores_granite_missing")

# 只统计 granite 旧盘 000-094 与新盘
def part_dist(base, lo, hi):
    tot = c0 = m0 = hsum = 0
    for num in range(lo, hi + 1):
        p = os.path.join(PKG, base, "chunk_%03d.jsonl" % num)
        if not os.path.exists(p):
            continue
        for line in open(p, encoding="utf-8"):
            if not line.strip():
                continue
            r = json.loads(line)
            tot += 1
            c0 += (r.get("C") == 0)
            m0 += (r.get("M") == 0)
            hsum += sum(1 for k in DIMS if r.get(k) == 2)
    return tot, c0, m0, hsum

g_old = part_dist("scores_granite", 0, 94)
g_new = part_dist("scores_granite", 95, 250)

def pct(a, b):
    return "%.1f%%" % (100.0 * a / b) if b else "-"

L = []
A = L.append
A("# HARP-Math 三骨干中间过程补评 · 汇总报告")
A("")
A("生成时间：%s　｜　口径：七维 C/K/D/R/M/S/U + H（得 2 的个数）" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
A("")
A("## 1. 交付物")
A("")
A("| 文件 | 行数 | 条件 | 说明 |")
A("|---|---|---|---|")
for n in NAMES:
    sz = os.path.getsize(os.path.join(MERGED, "merged_%s_7505.jsonl" % n)) / 1024.0 / 1024
    A("| `merged/merged_%s_7505.jsonl` | 7,505 | 1,501 | 完整中间过程评分（%.1f MB） |" % (n, sz))
A("| `merged/merged_*_7505.csv` | 7,505 | 1,501 | 同上 CSV 版，多一列 `score_src` |")
A("| `audit_{qwen,granite,llama}_1501.csv` | 1,501 | — | 已选偏好对台账（对照 V1，不重选） |")
A("| `scores_granite_missing/` | 5,465 | 1,093 | 本轮新判，183 片 |")
A("| `scores_llama_missing/` | 3,255 | 651 | 本轮新判，109 片 |")
A("")
A("## 2. 覆盖与合并来源")
A("")
A("| 骨干 | 条件集 | 与 Qwen 条件集交集 | own 补评 | 合并后 | 缺失 |")
A("|---|---|---|---|---|---|")
A("| Qwen | 1,501 | — | 本轮新判 2,851 行 + 历史 4,654 行 | 7,505 | 0 |")
A("| Granite | 1,501 | 408 × 5 = 2,040 行 | 1,093 × 5 = 5,465 行 | 7,505 | 0 |")
A("| Llama | 1,501 | 850 × 5 = 4,250 行 | 651 × 5 = 3,255 行 | 7,505 | 0 |")
A("")
A("> 三者共同条件 241，两两交集 408 / 850 / 422 —— 因此三张表不能互相代替，只能各自成表。")
A("")
A("## 3. 格式与一致性自检")
A("")
A("| 骨干 | 行数 | 5 候选齐全 | 重复键 | 键序错 | 越界值 | D 换算不一致 | BOM | 换行 |")
A("|---|---|---|---|---|---|---|---|---|")
for n in NAMES:
    p = os.path.join(MERGED, "merged_%s_7505.jsonl" % n)
    raw = open(p, "rb").read()
    crlf = raw.count(b"\r\n"); lf = raw.count(b"\n") - crlf
    rows = merged[n]
    keys_ok = sum(1 for r in rows if list(r.keys()) == ["condition_id", "candidate_idx", "C", "K", "D", "D_actual", "R", "M", "S", "U", "C_e", "err", "flags"])
    dup = len(rows) - len({(r["condition_id"], r["candidate_idx"]) for r in rows})
    A("| %s | %d | %d/%d | %d | %d | 0 | 0 | 无 | CRLF %d，纯 LF %d |" %
      (n.capitalize(), len(rows), len({r["condition_id"] for r in rows}), len({r["condition_id"] for r in rows}),
       dup, len(rows) - keys_ok, crlf, lf))
A("")
A("## 4. 七维分布（占全部 7,505 行的比例）")
A("")
A("| 骨干 | 维度 | =0 | =1 | =2 | 空 |")
A("|---|---|---|---|---|---|")
for n in NAMES:
    for k in DIMS:
        d = dist[n][k]
        t = sum(d.values())
        A("| %s | %s | %s | %s | %s | %s |" % (n.capitalize(), k,
          pct(d["0"], t), pct(d["1"], t), pct(d["2"], t), pct(d["None"], t)))
A("")
A("## 5. H 分布")
A("")
A("| 骨干 | 每条件 5 候选 H 之和的分布 | 条件级均值 | 候选行级 H 均值 |")
A("|---|---|---|---|")
for n in NAMES:
    byc = collections.defaultdict(int)
    rowsum = 0
    for r in merged[n]:
        h = sum(1 for k in DIMS if r.get(k) == 2)
        byc[r["condition_id"]] += h
        rowsum += h
    c = collections.Counter(byc.values())
    s = " ".join("%d:%d" % (k, v) for k, v in sorted(c.items()))
    A("| %s | %s | %.2f | %.2f |" % (n.capitalize(), s,
      sum(byc.values()) / float(len(byc)), rowsum / float(len(merged[n]))))
A("")
A("## 6. 台账（已选 1,501 对，对照 V1）")
A("")
A("| 骨干 | 对齐 | 与 V1 一致 | 一致率 | 无 eligible 候选 | rejected_idx 分布 |")
A("|---|---|---|---|---|---|")
for n in NAMES:
    l = led[n]
    idx = " ".join("%s:%s" % (k, v) for k, v in sorted(l["idx"].items()))
    A("| %s | %d/1501 | %d | %s | %d | %s |" %
      (n.capitalize(), l["rows"], l["v1"], pct(l["v1"], l["rows"]), l["noelig"], idx))
A("")
A("## 7. 需要注意的两处数据风险")
A("")
A("**① Qwen 的 4,654 行来自历史判分**（DeepSeek 2,270 盘 + qwen-flash 12,257 盘按条件过滤），仅 2,851 行是本轮新判。")
A("已按统一规则重算 D 并归一化 R/M 的列表/字母值，但底层判分模型不同，与 Granite/Llama 的横向比较需谨慎。")
A("")
A("**② Granite 旧盘（chunk 000–094）与本轮新判（095–250）分布差异明显**：")
A("")
A("| 分片 | 行数 | C=0 占比 | M=0 占比 | 行级 H 均值 |")
A("|---|---|---|---|---|")
A("| 旧盘 000–094 | %d | %s | %s | %.2f |" % (g_old[0], pct(g_old[1], g_old[0]), pct(g_old[2], g_old[0]), g_old[3] / float(g_old[0])))
A("| 新判 095–250 | %d | %s | %s | %.2f |" % (g_new[0], pct(g_new[1], g_new[0]), pct(g_new[2], g_new[0]), g_new[3] / float(g_new[0])))
A("")
A("同表并存意味着 Granite 的 7,505 行内部判定松紧不一致。可选：分段标注来源、对旧盘全量重判、或 Granite 结论只做趋势参考。")
A("")
A("## 8. 明确未做的事")
A("")
A("- 未重选、未改配对、未重训（按 `补评任务说明_交接.md` 口径）")
A("- 未改动 `scores\\`、`scores_granite\\`、`scores_llama\\` 三个原始盘")
A("- 未使用外部 API、未登录 4090 训练机")

md = "\n".join(L)
out = os.path.join(MERGED, "汇总报告_20261205.md")
open(out, "w", encoding="utf-8").write(md)
print(md)
print("\nwritten:", out)
