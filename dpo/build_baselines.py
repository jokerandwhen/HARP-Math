"""Build Random, Chosen-only, Rank inputs and SimPO on identical main conditions."""
import os
import random
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harp_checks import (atomic_json, atomic_jsonl, complete_output, load_records,
                         main_condition_ids, pool_index)

INFO = {"formatting": "sharegpt", "ranking": True,
        "columns": {"messages": "conversations", "chosen": "chosen", "rejected": "rejected"},
        "tags": {"role_tag": "from", "content_tag": "value", "user_tag": "human", "assistant_tag": "gpt"}}


def main():
    src = load_records(os.environ.get("MAIN_PAIRS", "harp_dpo_v1_1500.json"))
    groups, prompts = pool_index(load_records(os.environ.get("CAND_POOL", "cand_full.jsonl")))
    expect = int(os.environ.get("EXPECT", "1500"))
    ids = main_condition_ids(src, groups, prompts, expect)
    output = Path(os.environ.get("BASELINES_OUT", "dpo_baselines"))
    rng = random.Random(int(os.environ.get("SEED", "42")))
    random_pairs, chosen_only, rank_inputs = [], [], []
    for pair, cid in zip(src, ids):
        if not complete_output(pair.get("chosen", {}).get("value")):
            raise ValueError("Incomplete main chosen output: %s" % cid)
        candidates = sorted(groups[cid].values(), key=lambda r: r["candidate_idx"])
        if any(not isinstance(r.get("raw_output"), str) or not r["raw_output"].strip() for r in candidates):
            raise ValueError("Empty original candidate: %s" % cid)
        a, b = rng.sample(candidates, 2)
        if rng.random() < 0.5:
            a, b = b, a
        random_pairs.append({"condition_id": cid,
            "conversations": [{"from": "human", "value": prompts[cid]}],
            "chosen": {"from": "gpt", "value": a["raw_output"]},
            "rejected": {"from": "gpt", "value": b["raw_output"]},
            "reason": "random pairing and random direction"})
        chosen_only.append({"condition_id": cid, "messages": [
            {"role": "user", "content": pair["conversations"][0]["value"]},
            {"role": "assistant", "content": pair["chosen"]["value"]}]})
        rank_inputs.append({"condition_id": cid, "prompt": prompts[cid],
                            "candidate_indices": [r["candidate_idx"] for r in candidates],
                            "candidates": [r["raw_output"] for r in candidates]})
    # No truncated/end-marker filter: all controls use the same original five-candidate pool.
    # All batches have been validated before any outputs are replaced.
    for name, pairs in (("random_1500", random_pairs), ("simpo_1500", src)):
        d = output / name
        atomic_json(d / "train.json", pairs)
        atomic_json(d / "dataset_info.json", {name: dict(INFO, file_name="train.json")})
    d = output / "chosen_only_1500"
    atomic_json(d / "train.json", chosen_only)
    atomic_json(d / "dataset_info.json", {"chosen_only_1500": {
        "file_name": "train.json", "formatting": "sharegpt", "columns": {"messages": "messages"},
        "tags": {"role_tag": "role", "content_tag": "content", "user_tag": "user", "assistant_tag": "assistant"}}})
    atomic_jsonl(output / "rank_1500/conditions.jsonl", rank_inputs)
    print("All controls:", expect, "identical conditions; SimPO retains the exact main pairs")


if __name__ == "__main__":
    main()
