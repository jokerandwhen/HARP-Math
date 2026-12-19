#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build HVR-DPO pairs. Validate the entire batch before atomically writing it.

CAND_SCORES: candidate JSONL; REVISIONS: revision JSONL; OUT: output JSONL.
EXPECT defaults to 1500. A revision needs text, seven rescore fields, answer_ok,
analysis_ok, human='通过' and two reviewers. Status fields may be nested in
revision_rescore. A candidate is eligible only when valid, repairable=true,
all seven scores are determinable and at least one dimension is below 2.
When supplied, rejected_idx must match the selected candidate.
"""
import os
import sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harp_checks import DIMS, atomic_jsonl, load_records, pool_index, revision_ok, score_ok


def main():
    src = os.environ.get("CAND_SCORES", "cand_scores.jsonl")
    revfile = os.environ.get("REVISIONS", "revisions.jsonl")
    out = os.environ.get("OUT", "dpo_pairs_1500.jsonl")
    expect = int(os.environ.get("EXPECT", "1500"))
    groups, prompts = pool_index(load_records(src))
    revisions = {}
    for row in load_records(revfile):
        cid = row["condition_id"]
        if cid in revisions:
            raise ValueError("Duplicate revision condition: %s" % cid)
        revisions[cid] = row
    pairs, skipped = [], Counter()
    for cid, candidates in sorted(groups.items()):
        if len(candidates) != 5:
            skipped["not_five_candidates"] += 1
            continue
        eligible = [r for r in candidates.values()
                    if r.get("valid") is not False and r.get("repairable") is True
                    and isinstance(r.get("raw_output"), str) and r["raw_output"].strip()
                    and all(score_ok(r.get(k), k) for k in DIMS)
                    and any(r[k] != 2 for k in DIMS)]
        if not eligible:
            skipped["no_eligible_candidate"] += 1
            continue
        rejected = min(eligible, key=lambda r: (sum(r[k] == 2 for k in DIMS), r["candidate_idx"]))
        revision = revisions.get(cid)
        if revision is None:
            skipped["no_revision"] += 1
            continue
        ok, why = revision_ok(revision)
        if not ok:
            skipped[why] += 1
            continue
        source_idx = revision.get("rejected_idx", revision.get("source_candidate_idx"))
        if source_idx is not None and source_idx != rejected["candidate_idx"]:
            raise ValueError("Revision source candidate mismatch: %s" % cid)
        if revision.get("prompt") is not None and revision["prompt"] != prompts[cid]:
            raise ValueError("Revision prompt differs: %s" % cid)
        chosen = revision["text"]
        if chosen.strip() == rejected["raw_output"].strip():
            skipped["identical_chosen_rejected"] += 1
            continue
        pairs.append({
            "condition_id": cid,
            "source_candidate_idx": rejected["candidate_idx"],
            "conversations": [{"from": "human", "value": prompts[cid]}],
            "chosen": {"from": "gpt", "value": chosen},
            "rejected": {"from": "gpt", "value": rejected["raw_output"]},
            "reason": "V1: H=%d; original candidate vs verified revision" % sum(rejected[k] == 2 for k in DIMS),
        })
    if len(pairs) != expect:
        raise ValueError("合格 %d / 预期 %d；未写出或覆盖训练文件。淘汰：%s" % (len(pairs), expect, dict(skipped)))
    atomic_jsonl(out, pairs)
    print("pairs", len(pairs), "skipped", dict(skipped), "->", out)


if __name__ == "__main__":
    main()
