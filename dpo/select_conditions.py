#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按论文 3.5 节从候选池中筛选训练条件，并确定每个条件的拒选（修订）候选。

论文 3.5 节的口径
1. 每个条件由 RAJ-SFT 模型生成 5 个候选，经 GPT-6.1 Sol 七维评分并给出缺陷反馈；
2. 按“各组条件下至少一维明确未达标的候选数量”，优先处理未达标候选较多且
   包含可修订缺陷的条件；
3. 对选定的条件，从 输出有效（valid=true）、七维评分均可判定（无 null）、
   至少一维未达标（存在低于 2 的分数）、存在可修订缺陷（repairable=true） 的
   候选中确定修订对象：取确认达标维度数 H（七维中得 2 分的个数，0—7）最小者；
   H 并列时取原始候选编号 candidate_idx 最小者；
4. 按上述条件顺序累计收集，取满 EXPECT（默认 1,500）个条件；每个条件最多一对。
   条件之间按未达标候选数降序，并列时按条件池文件中的先后顺序（确定性并列规则，
   与候选之间“编号最小者优先”的并列规则一致）。

输入（dpo/score_candidates.py 的输出 cand_scores.jsonl，JSON/JSONL 均可）
    每行至少含 condition_id、candidate_idx、prompt、targets、
    C、K、D、R、M、S、U、valid、repairable。

输出（--out，默认 selected_conditions.jsonl）
    rank, condition_id, condition_index(若输入含), n_unmet_candidates,
    n_eligible_candidates, rejected_idx, H, scores{C,K,D,R,M,S,U}, prompt, targets

    另可用 --ranked-out 写出全部具备可修订候选的条件（按优先顺序，含 rank 与
    selected 标记），供按顺序补足或人工核查。

用法
    python dpo/select_conditions.py --scores cand_scores.jsonl \\
        --out selected_conditions.jsonl --expect 1500
    SELECTED=selected_conditions.jsonl python dpo/revise_candidates.py
"""
import argparse
import os
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harp_checks import (DIMS, atomic_jsonl, candidate_eligible, load_records,
                         pool_index, score_ok)


def explicitly_unmet(row):
    """至少一维有明确（非 null）的低于 2 分的评分。"""
    return any(score_ok(row.get(d), d) and row.get(d) != 2 for d in DIMS)


def h_score(row):
    """确认达标维度数 H：七维中得 2 分的个数（0—7）。"""
    return sum(1 for d in DIMS if row.get(d) == 2)


def condition_index_of(rows):
    for r in rows:
        v = r.get("condition_index")
        if isinstance(v, int) and not isinstance(v, bool):
            return v
        if isinstance(v, str) and v.isdigit():
            return int(v)
    return None


def rank_conditions(rows, num_candidates):
    """返回 (按优先顺序排列的可入选条件列表, 统计信息)。"""
    groups, prompts = pool_index(rows)
    stats = {"conditions_total": len(groups), "skipped_not_five": 0,
             "skipped_no_eligible": 0, "skipped_no_repairable": 0,
             "candidates_total": len(rows), "candidates_missing_valid": 0,
             "candidates_missing_repairable": 0}
    first_seen = {}
    for i, r in enumerate(rows):
        cid = r["condition_id"]
        if cid not in first_seen:
            first_seen[cid] = i
    for r in rows:
        if "valid" not in r:
            stats["candidates_missing_valid"] += 1
        if "repairable" not in r:
            stats["candidates_missing_repairable"] += 1

    ranked = []
    for cid, candidates in groups.items():
        cand_rows = [candidates[i] for i in sorted(candidates)]
        if len(cand_rows) != num_candidates:
            stats["skipped_not_five"] += 1
            continue
        unmet_count = sum(1 for r in cand_rows if explicitly_unmet(r))
        elig = [r for r in cand_rows if candidate_eligible(r)]
        if not elig:
            # 区分“没有任何可修订候选”的原因：是否有 repairable=true 但维度不全等
            if any(r.get("repairable") is True for r in cand_rows):
                stats["skipped_no_eligible"] += 1
            else:
                stats["skipped_no_repairable"] += 1
            continue
        rejected = min(elig, key=lambda r: (h_score(r), r["candidate_idx"]))
        ranked.append({
            "condition_id": cid,
            "condition_index": condition_index_of(cand_rows),
            "n_unmet_candidates": unmet_count,
            "n_eligible_candidates": len(elig),
            "rejected_idx": rejected["candidate_idx"],
            "H": h_score(rejected),
            "scores": {d: rejected.get(d) for d in DIMS},
            "prompt": prompts[cid],
            "targets": rejected.get("targets"),
            "_order": first_seen[cid],
        })
    ranked.sort(key=lambda r: (-r["n_unmet_candidates"], r["_order"]))
    return ranked, stats


def main():
    ap = argparse.ArgumentParser(description="按论文 3.5 节筛选 DPO 训练条件（1,500 个）")
    ap.add_argument("--scores", default=os.environ.get("CAND_SCORES", "cand_scores.jsonl"),
                    help="dpo/score_candidates.py 输出的候选评分 JSONL")
    ap.add_argument("--out", default=os.environ.get("SELECTED_OUT", "selected_conditions.jsonl"),
                    help="入选的 EXPECT 个条件（按优先顺序排列）")
    ap.add_argument("--expect", type=int, default=int(os.environ.get("EXPECT", "1500")),
                    help="需要选出的条件数，默认 1500；<=0 表示输出全部可入选条件")
    ap.add_argument("--num-candidates", type=int, default=5,
                    help="每个条件应有的候选数，论文为 5")
    ap.add_argument("--ranked-out", default="",
                    help="可选：写出全部可入选条件的完整排序（含 selected 标记）")
    args = ap.parse_args()

    if args.num_candidates < 1:
        ap.error("--num-candidates must be positive")
    rows = load_records(args.scores)
    ranked, stats = rank_conditions(rows, args.num_candidates)
    stats["conditions_with_eligible_candidate"] = len(ranked)

    if args.expect > 0 and len(ranked) < args.expect:
        raise ValueError(
            "可入选条件 %d 个，少于 EXPECT=%d（条件池 %d，非 %d 候选跳过 %d，"
            "无 repairable=true 候选 %d，有 repairable 但无完整可评候选 %d）；"
            "请检查评分文件是否包含 valid/repairable 字段"
            % (len(ranked), args.expect, stats["conditions_total"],
               args.num_candidates, stats["skipped_not_five"],
               stats["skipped_no_repairable"], stats["skipped_no_eligible"]))

    chosen = ranked if args.expect <= 0 else ranked[:args.expect]
    out_rows = []
    for i, r in enumerate(chosen, 1):
        out_rows.append({
            "rank": i,
            "condition_id": r["condition_id"],
            "condition_index": r["condition_index"],
            "n_unmet_candidates": r["n_unmet_candidates"],
            "n_eligible_candidates": r["n_eligible_candidates"],
            "rejected_idx": r["rejected_idx"],
            "H": r["H"],
            "scores": r["scores"],
            "prompt": r["prompt"],
            "targets": r["targets"],
        })
    atomic_jsonl(args.out, out_rows)

    if args.ranked_out:
        ranked_rows = []
        for i, r in enumerate(ranked, 1):
            ranked_rows.append({
                "rank": i,
                "selected": i <= len(chosen),
                "condition_id": r["condition_id"],
                "condition_index": r["condition_index"],
                "n_unmet_candidates": r["n_unmet_candidates"],
                "n_eligible_candidates": r["n_eligible_candidates"],
                "rejected_idx": r["rejected_idx"],
                "H": r["H"],
                "scores": r["scores"],
            })
        atomic_jsonl(args.ranked_out, ranked_rows)

    unsel = ranked[len(chosen):]
    print("条件池 %d（候选 %d），非 %d 候选跳过 %d；无 repairable=true 候选 %d；"
          "有 repairable 但无完整可评候选 %d"
          % (stats["conditions_total"], stats["candidates_total"], args.num_candidates,
             stats["skipped_not_five"], stats["skipped_no_repairable"],
             stats["skipped_no_eligible"]), flush=True)
    if stats["candidates_missing_repairable"]:
        print("提示：%d/%d 个候选缺少 repairable 字段（将被视为不可修订）；"
              "缺少 valid 字段 %d 个"
              % (stats["candidates_missing_repairable"], stats["candidates_total"],
                 stats["candidates_missing_valid"]), flush=True)
    print("具备可修订候选的条件 %d 个；入选 %d 个 -> %s"
          % (len(ranked), len(chosen), args.out), flush=True)
    print("入选条件未达标候选数分布：%s"
          % dict(sorted(Counter(r["n_unmet_candidates"] for r in chosen).items())), flush=True)
    print("入选条件拒选 H 分布：%s"
          % dict(sorted(Counter(r["H"] for r in chosen).items())), flush=True)
    if unsel:
        print("未入选的 %d 个条件中，未达标候选数最大为 %d（入选条件最小为 %d）"
              % (len(unsel), unsel[0]["n_unmet_candidates"],
                 chosen[-1]["n_unmet_candidates"] if chosen else -1), flush=True)
    if args.ranked_out:
        print("完整排序 -> %s" % args.ranked_out, flush=True)


if __name__ == "__main__":
    main()
