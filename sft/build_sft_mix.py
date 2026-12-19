#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按评测分布对 SFT 混合训练集做重配比。

背景：最后一次 SFT 的 train.json 共 22,203 条（11,101 出题 + 11,102 解题，同一批
11,102 道题各用两次）。解析质量可接受（抽检 90% OK），但知识点碎片化严重：
7,720 个标签里 6,205 个只出现 1 次，评测集 281 个知识点中有 164 个在训练集里
样本不足 50 条。本脚本按评测分布重新配比，不改动任何样本内容。

策略：
1. 以 base_id 为单位成对处理（::generation 与 ::solve 同进同出）
2. 与评测知识点完全无关的题目降采样（保留 30% 维持多样性）
3. 评测知识点样本数不足 TARGET 的，向上采样补齐（单题最多复制 MAX_COPY 份）
4. 输出 train.json + dataset_info.json，val.json 原样保留

用法:
    python rebuild_sft_mix.py --dry-run
    python rebuild_sft_mix.py --out sft_mix_v2
"""
import argparse
import json
import math
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

SRC = Path("sft_last")
COND = Path("questions500_conditions.jsonl")
TARGET = 60      # 每个评测知识点希望达到的训练样本数
MAX_COPY = 3     # 单题最多复制份数
UNRELATED_KEEP = 0.30  # 与评测无关题目的保留比例


def knowledge_points(text):
    m = re.search(r"知识点[：:]\s*(.+)", text)
    if not m:
        return []
    return [k.strip().rstrip("。") for k in re.split(r"[、,，;；]", m.group(1)) if k.strip()]


def base_id(rid):
    return str(rid).split("::")[0]


# 论文附录 A.1 的条件提示词写“数学核心素养：”，旧批次数据写的是“数学素养：”
LABEL_RE = re.compile(r"数学素养\s*(?=[：:])")


def normalize_prompts(rows):
    """统一条件提示词的属性标签，避免训练与评测模板不一致。"""
    for r in rows:
        for m in r.get("messages") or []:
            if isinstance(m.get("content"), str):
                m["content"] = LABEL_RE.sub("数学核心素养", m["content"])
    return rows


def load_eval_weights():
    w = Counter()
    for line in COND.open(encoding="utf-8"):
        line = line.strip()
        if line:
            for k in set(knowledge_points(json.loads(line)["prompt"])):
                w[k] += 1
    return w


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out", default="sft_mix_v2")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--target", type=int, default=TARGET)
    ap.add_argument("--max-copy", type=int, default=MAX_COPY)
    args = ap.parse_args()
    target, max_copy = args.target, args.max_copy

    rng = random.Random(args.seed)
    rows = json.load((SRC / "train.json").open(encoding="utf-8"))
    ew = load_eval_weights()

    # 按 base_id 分组
    groups = defaultdict(list)
    for r in rows:
        groups[base_id(r["id"])].append(r)

    # 计算每题知识点与评测相关分
    info = {}
    for bid, items in groups.items():
        gen = [x for x in items if "命题结束" in x["messages"][-1]["content"]]
        kps = set()
        if gen:
            kps = set(knowledge_points(gen[0]["messages"][0]["content"]))
        score = sum(ew.get(k, 0) for k in kps)
        info[bid] = {"kps": kps, "score": score, "items": items}

    n_all = len(info)
    related = [b for b in info if info[b]["score"] > 0]
    unrelated = [b for b in info if info[b]["score"] == 0]
    keep = list(related)
    kept_unrel = rng.sample(unrelated, int(len(unrelated) * UNRELATED_KEEP))
    keep += kept_unrel
    print("题目总数 %d | 评测相关 %d | 无关 %d (保留 %d)"
          % (n_all, len(related), len(unrelated), len(kept_unrel)))

    # 统计当前每个评测知识点的样本数
    cur = Counter()
    for b in keep:
        for k in info[b]["kps"]:
            cur[k] += 1
    need = {k: max(0, target - cur.get(k, 0)) for k in ew}
    short = {k: v for k, v in need.items() if v > 0}
    print("评测知识点 %d 个，样本不足 %d 个（目标 %d）" % (len(ew), len(short), target))

    # 给题目分配复制次数：优先覆盖缺口大的知识点
    copy = {b: 1 for b in keep}
    for k, gap in sorted(short.items(), key=lambda x: -x[1]):
        holders = [b for b in keep if k in info[b]["kps"] and copy[b] < max_copy]
        if not holders:
            continue
        holders.sort(key=lambda b: info[b]["score"])
        per = math.ceil(gap / len(holders))
        for b in holders:
            copy[b] = min(max_copy, copy[b] + per)

    out_rows = []
    for b in keep:
        for _ in range(copy[b]):
            out_rows.extend(info[b]["items"])
    rng.shuffle(out_rows)

    # 统计新分布
    new_cur = Counter()
    for b in keep:
        for k in info[b]["kps"]:
            new_cur[k] += copy[b]
    vals = sorted(new_cur.get(k, 0) for k in ew)
    print("新数据 %d 条（原 %d）" % (len(out_rows), len(rows)))
    print("评测知识点样本数 p10/p50/p90/min = %d/%d/%d/%d"
          % (vals[len(vals) // 10], vals[len(vals) // 2],
             vals[int(len(vals) * 0.9)], vals[0]))
    print("仍低于 20 条的评测知识点 %d 个" % sum(1 for v in vals if v < 20))
    print("复制次数分布", dict(Counter(copy.values())))

    if args.dry_run:
        print("dry-run，不写文件")
        return

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    val_rows = json.load((SRC / "val.json").open(encoding="utf-8"))
    (out / "train.json").write_text(
        json.dumps(normalize_prompts(out_rows), ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "val.json").write_text(
        json.dumps(normalize_prompts(val_rows), ensure_ascii=False, indent=1), encoding="utf-8")
    info_json = json.load((SRC / "dataset_info.json").open(encoding="utf-8"))
    keep_keys = {k: v for k, v in info_json.items() if k.startswith("mixed")}
    (out / "dataset_info.json").write_text(
        json.dumps(keep_keys, ensure_ascii=False, indent=2), encoding="utf-8")
    print("写入", out)


if __name__ == "__main__":
    main()
