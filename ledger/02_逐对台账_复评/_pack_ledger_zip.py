# -*- coding: utf-8 -*-
"""打包 HARP_偏好对逐对台账_20261206.zip，并做交付前一致性校验"""
import os, json, zipfile, glob

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
OUT = os.path.join(PKG, "台账_逐对")
ZIP = os.path.join(PKG, "HARP_偏好对逐对台账_20261206.zip")

# 1) 交付前校验
def jl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]

bad = []
for bb in ("qwen", "granite", "llama"):
    led = jl(os.path.join(OUT, "ledger_%s_1501.jsonl" % bb))
    rsc = jl(os.path.join(OUT, "rescore_%s.jsonl" % bb))
    if len(led) != 1501 or len(rsc) != 1501:
        bad.append("%s 行数 %d/%d" % (bb, len(led), len(rsc)))
    if sum(1 for r in led if not r.get("revision_rescore")) != 0:
        bad.append("%s 存在未回填 revision_rescore" % bb)
    ids_l = [r["pair_id"] for r in led]
    by_cid = {s["condition_id"]: s for s in rsc}
    if len(by_cid) != 1501:
        bad.append("%s rescore condition_id 数 %d" % (bb, len(by_cid)))
    miss = [r["pair_id"] for r in led if r["condition_id"] not in by_cid]
    if miss:
        bad.append("%s 缺复评 %d 条" % (bb, len(miss)))
    if len(set(ids_l)) != 1501:
        bad.append("%s pair_id 重复" % bb)
    # 修订稿分维度与 rescore 一致
    for r in led:
        s = by_cid[r["condition_id"]]
        v = r["revision_rescore"]
        if (v["C"], v["K"], v["D"], v["R"], v["M"], v["S"], v["U"]) != (
                s["C"], s["K"], s["D"], s["R"], s["M"], s["S"], s["U"]):
            bad.append("%s %s 台账与 rescore 分数不一致" % (bb, r["pair_id"])); break
print("校验问题:", bad if bad else "无")
assert not bad, bad

# 2) 打包
items = []
items.append((os.path.join(PKG, "台账说明.md"), "台账说明.md"))
items.append((os.path.join(PKG, "汇总_三骨干审核统计.csv"), "汇总_三骨干审核统计.csv"))
items.append((os.path.join(PKG, "汇总_七维修复对比.csv"), "汇总_七维修复对比.csv"))
for p in sorted(glob.glob(os.path.join(OUT, "*"))):
    if os.path.isdir(p):
        for f in sorted(glob.glob(os.path.join(p, "*"))):
            if os.path.isfile(f) and not os.path.basename(f).startswith("_"):
                items.append((f, "台账_逐对/%s/%s" % (os.path.basename(p), os.path.basename(f))))
    else:
        items.append((p, "台账_逐对/%s" % os.path.basename(p)))
for s in ("_ledger_build.py", "_ledger_check.py", "_ledger_export.py", "_rescore_merge.py",
          "_rescore_check.py", "_ledger_report.py", "_patch_d1489.py"):
    p = os.path.join(PKG, s)
    if os.path.exists(p):
        items.append((p, "脚本/%s" % s))

with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    for src, arc in items:
        z.write(src, arc)

size = os.path.getsize(ZIP)
print("zip:", ZIP, "files", len(items), "%.1f MB" % (size / 1048576.0))
with zipfile.ZipFile(ZIP) as z:
    names = z.namelist()
    print("check:", len(names), "entries, badzip", z.testzip())
for n in names:
    print("  ", n)
