# -*- coding: utf-8 -*-
"""全量检查：分片是否都有对应输出、是否全部通过 _v2_check_corr 规则"""
import json, os, glob, subprocess, sys

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
INP = os.path.join(PKG, "_v2_work", "rejudge_input")
OUT = os.path.join(PKG, "_v2_work", "corrections")

todo = sorted(glob.glob(os.path.join(INP, "*.jsonl")))
miss, bad = [], []
for p in todo:
    name = os.path.basename(p).replace("rejudge_", "corr_")
    o = os.path.join(OUT, name)
    if not os.path.exists(o):
        miss.append(name); continue
    r = subprocess.run([sys.executable, os.path.join(PKG, "_v2_check_corr.py"), "--shard", p, "--out", o],
                       capture_output=True, text=True)
    if r.returncode != 0:
        bad.append((name, (r.stdout or r.stderr).strip().splitlines()[0]))
print("shards", len(todo), "missing", len(miss), "failing", len(bad))
for m in miss:
    print("  MISSING", m)
for b in bad:
    print("  FAIL", b[0], b[1])
