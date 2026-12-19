# -*- coding: utf-8 -*-
"""打包 v2 交付 zip（只打 v2 产物，v1 原表不进包）"""
import os, zipfile, datetime

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
OUT = os.path.join(PKG, "HARP_DPO补评任务包_20261205_v2.zip")

FILES = [
    "汇总报告_v2.md",
    "provenance.md",
    "c_corrections.jsonl",
    "verify_merged_v2.json",
    "C_REJUDGE_SPEC_v2.md",
    "selection_qwen_1501.csv",
    "selection_granite_1501.csv",
    "selection_llama_1501.csv",
    "selection_qwen_no_eligible_v2.json",
    "selection_granite_no_eligible_v2.json",
    "selection_llama_no_eligible_v2.json",
    "audit_qwen_1501_v2.csv",
    "audit_granite_1501_v2.csv",
    "audit_llama_1501_v2.csv",
]
for bb in ("qwen", "granite", "llama"):
    FILES.append(os.path.join("merged_v2", "merged_%s_7505.jsonl" % bb))
    FILES.append(os.path.join("merged_v2", "merged_%s_7505.csv" % bb))

missing = [f for f in FILES if not os.path.exists(os.path.join(PKG, f))]
if missing:
    raise SystemExit("缺文件：" + repr(missing))

with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    for f in FILES:
        z.write(os.path.join(PKG, f), arcname=f.replace("\\", "/"))

size = os.path.getsize(OUT)
print("zip ->", OUT)
print("files", len(FILES), "size %.1f MB" % (size / 1048576))
with zipfile.ZipFile(OUT) as z:
    bad = z.testzip()
    print("testzip", bad, "entries", len(z.namelist()))
