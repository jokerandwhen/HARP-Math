"""Rank control: same complete condition set, first vs last by candidate ID."""
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harp_checks import atomic_json, load_records, main_condition_ids, pool_index


def main():
    pool = os.environ.get("CAND_POOL", "cand_full.jsonl")
    ranked_path = os.environ.get("RANKED", "dpo_baselines/rank_1500/ranked.jsonl")
    main_path = os.environ.get("MAIN_PAIRS", "harp_dpo_v1_1500.json")
    out = Path(os.environ.get("RANK_OUT", "dpo_baselines/rank_1500"))
    expect = int(os.environ.get("EXPECT", "1500"))
    groups, prompts = pool_index(load_records(pool))
    ids = main_condition_ids(load_records(main_path), groups, prompts, expect)
    ranked = {}
    for r in load_records(ranked_path):
        cid = r["condition_id"]
        if cid in ranked:
            raise ValueError("Duplicate ranking condition: %s" % cid)
        ranked[cid] = r["ranking"]
    pairs = []
    for cid in ids:
        order = ranked.get(cid)
        candidates = groups[cid]
        if (not isinstance(order, list) or len(order) != 5
                or any(type(i) is not int for i in order)
                or len(set(order)) != 5 or set(order) != set(candidates)):
            raise ValueError("Missing/invalid five-candidate ranking: %s" % cid)
        best, worst = candidates[order[0]], candidates[order[-1]]
        for row in (best, worst):
            if not isinstance(row.get("raw_output"), str) or not row["raw_output"].strip():
                raise ValueError("Empty ranked output: %s" % cid)
        pairs.append({"condition_id": cid,
                      "conversations": [{"from": "human", "value": prompts[cid]}],
                      "chosen": {"from": "gpt", "value": best["raw_output"]},
                      "rejected": {"from": "gpt", "value": worst["raw_output"]},
                      "reason": "rank-based pair 1 > 5"})
    assert len(pairs) == expect and {p["condition_id"] for p in pairs} == set(ids)
    atomic_json(out / "train.json", pairs)
    atomic_json(out / "dataset_info.json", {"rank_1500": {
        "file_name": "train.json", "formatting": "sharegpt", "ranking": True,
        "columns": {"messages": "conversations", "chosen": "chosen", "rejected": "rejected"},
        "tags": {"role_tag": "from", "content_tag": "value", "user_tag": "human", "assistant_tag": "gpt"}}})
    print("rank pairs", len(pairs), "->", out)


if __name__ == "__main__":
    main()
