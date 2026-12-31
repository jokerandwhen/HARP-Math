#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""组装 RAJ-SFT 的联合监督数据（实际训练口径，`sft_last/train.json`）。

训练口径：
- 训练集 22,203 条 = 条件命题 11,101 条 + 数学解题 11,102 条；
- 验证集 2,110 条 = 条件命题 1,055 条 + 数学解题 1,055 条；
- 两类记录通过原题 ID 关联，数据划分以原题为单位，同一原题的命题与解题记录
  必须落在同一集合；
- 记录 ID 无重复；两类记录混合后按固定随机种子打乱，沿用 sharegpt messages 格式。

输入：四份已复核的 sharegpt JSON/JSONL（condition-generation / solve 各 train / val）。
    condition 记录 id 形如 "<原题ID>::generation"，solve 记录形如 "<原题ID>::solve"。

输出：<out>/train.json、<out>/val.json、<out>/dataset_info.json

用法：
    python sft/build_sft_mix.py \
      --gen-train /path/to/gen_train.jsonl --solve-train /path/to/solve_train.jsonl \
      --gen-val /path/to/gen_val.jsonl --solve-val /path/to/solve_val.jsonl \
      --out /path/to/sft_mix
"""
import argparse
import json
import random
from pathlib import Path

EXPECT = {
    "train": {"generation": 11101, "solve": 11102},
    "val": {"generation": 1055, "solve": 1055},
}
TAGS = {"role_tag": "role", "content_tag": "content",
        "user_tag": "user", "assistant_tag": "assistant"}


def load_rows(path):
    text = Path(path).read_text(encoding="utf-8-sig").strip()
    if not text:
        return []
    rows = json.loads(text) if text.startswith("[") else [
        json.loads(line) for line in text.splitlines() if line.strip()]
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        raise ValueError("输入必须为 JSON 对象数组或 JSONL：%s" % path)
    return rows


def base_id(rid):
    return str(rid).split("::")[0]


def check_split(name, gen_rows, solve_rows):
    for kind, rows, suffix in (("generation", gen_rows, "::generation"),
                               ("solve", solve_rows, "::solve")):
        seen = set()
        for row in rows:
            msgs = row.get("messages")
            if not isinstance(msgs, list) or len(msgs) != 2:
                raise ValueError("%s/%s 记录 messages 必须为两轮：%r" % (name, kind, row.get("id")))
            if msgs[0].get("role") != "user" or msgs[1].get("role") != "assistant":
                raise ValueError("%s/%s 记录角色必须为 user → assistant：%r" % (name, kind, row.get("id")))
            if not str(row.get("id", "")).endswith(suffix):
                raise ValueError("%s/%s 记录 id 应以 %s 结尾：%r" % (name, kind, suffix, row.get("id")))
            if not msgs[1].get("content", "").strip():
                raise ValueError("%s/%s 记录 assistant 输出为空：%r" % (name, kind, row.get("id")))
            if row["id"] in seen:
                raise ValueError("%s/%s 记录 id 重复：%r" % (name, kind, row["id"]))
            seen.add(row["id"])
    gen_ids = {base_id(r["id"]) for r in gen_rows}
    solve_ids = {base_id(r["id"]) for r in solve_rows}
    if gen_ids - solve_ids:
        raise ValueError("%s 有 %d 个命题记录缺少同原题的解题记录"
                         % (name, len(gen_ids - solve_ids)))
    want = EXPECT[name]
    if len(gen_rows) != want["generation"] or len(solve_rows) != want["solve"]:
        raise SystemExit(
            "%s 数量与训练集口径不一致：条件命题 %d（应为 %d），数学解题 %d（应为 %d）"
            % (name, len(gen_rows), want["generation"], len(solve_rows), want["solve"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--gen-train", required=True)
    ap.add_argument("--solve-train", required=True)
    ap.add_argument("--gen-val", required=True)
    ap.add_argument("--solve-val", required=True)
    ap.add_argument("--out", default="sft_mix")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    gen_train, solve_train = load_rows(args.gen_train), load_rows(args.solve_train)
    gen_val, solve_val = load_rows(args.gen_val), load_rows(args.solve_val)
    check_split("train", gen_train, solve_train)
    check_split("val", gen_val, solve_val)

    train_ids = {base_id(r["id"]) for r in gen_train}
    val_ids = {base_id(r["id"]) for r in gen_val}
    overlap = train_ids & val_ids
    if overlap:
        raise ValueError("训练集与验证集存在同原题记录（%d 个），划分必须以原题为单位" % len(overlap))

    rng = random.Random(args.seed)
    train = gen_train + solve_train
    val = gen_val + solve_val
    rng.shuffle(train)
    rng.shuffle(val)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "train.json").write_text(json.dumps(train, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "val.json").write_text(json.dumps(val, ensure_ascii=False, indent=1), encoding="utf-8")
    info = {
        "mixed_train": {"file_name": "train.json", "formatting": "sharegpt",
                        "columns": {"messages": "messages"}, "tags": TAGS},
        "mixed_val": {"file_name": "val.json", "formatting": "sharegpt",
                      "columns": {"messages": "messages"}, "tags": TAGS},
    }
    (out / "dataset_info.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print("train %d（命题 %d / 解题 %d）| val %d（命题 %d / 解题 %d）-> %s"
          % (len(train), len(gen_train), len(solve_train), len(val),
             len(gen_val), len(solve_val), out))


if __name__ == "__main__":
    main()
