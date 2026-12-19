"""按七维评分给候选排序：C=2 者优先，其次七维总分降序，最后按 candidate_idx 升序。

输入 cand_scores.jsonl（每条含 condition_id、candidate_idx、C/K/D/R/M/S/U），
输出 dpo_baselines/rank_1500/ranked.jsonl：
{"condition_id": ..., "ranking": [0, 2, 4, 1, 3]}
"""
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harp_checks import score_ok, pool_index, load_records, atomic_jsonl
from collections import defaultdict

DIMS = ["C", "K", "D", "R", "M", "S", "U"]
SRC = os.environ.get("RANK_SRC", "cand_scores.jsonl")
OUT_DIR = os.environ.get("RANK_OUT", "dpo_baselines/rank_1500")

groups, _ = pool_index(load_records(SRC))
ranked = []
for cid, candidates in sorted(groups.items()):
    rows = list(candidates.values())
    if len(rows) != 5 or any(not all(score_ok(r.get(d), d) for d in DIMS) for r in rows):
        continue  # Main-condition completeness is enforced by build_rank_pairs.py.
    order = sorted(rows, key=lambda r: (0 if r["C"] == 2 else 1, -sum(r[d] for d in DIMS), r["candidate_idx"]))
    ranked.append({"condition_id": cid, "ranking": [r["candidate_idx"] for r in order]})
atomic_jsonl(Path(OUT_DIR) / "ranked.jsonl", ranked)
print("ranked conditions", len(ranked))
