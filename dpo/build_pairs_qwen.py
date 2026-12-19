"""把「评分后的候选」组装成 DPO 偏好对。

输入：candidates_scored.jsonl，每行
    {"condition_id":..., "candidate_idx":0..4, "prompt":..., "raw_output":...
     ,"C":0/2, "K":0/1/2, "D":0/1/2, "R":0/1/2, "M":0/1/2, "S":0/2, "U":0/2}
     或含 "C_ok": true/false 的二值评分

输出：
    data/dpo_pairs.json          LLaMA-Factory alpaca 格式
    data/dataset_info.json

策略（每个条件取一对）：
    chosen   = 综合分最高的候选
    rejected = 综合分最低的候选
    若两者综合分相同 → 丢弃该条件（没有偏好信息）
    若 chosen 的 C 仍为 0（全错）→ 默认丢弃；--keep-bad 可保留
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

WEIGHTS = {"C": 3, "K": 2, "D": 1, "R": 1, "M": 1, "S": 1, "U": 1}


def score(row):
    total = 0.0
    for k, w in WEIGHTS.items():
        v = row.get(k)
        if v is None:
            continue
        total += w * (v / 2 if v > 1 else v)
    return round(total, 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scored", required=True)
    ap.add_argument("--out_dir", default="data")
    ap.add_argument("--keep-bad", action="store_true", help="即使最优候选也是错的也保留")
    args = ap.parse_args()

    groups = defaultdict(list)
    for line in Path(args.scored).open(encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            groups[r["condition_id"]].append(r)

    pairs, skipped = [], 0
    for cid, rows in groups.items():
        if len(rows) < 2:
            skipped += 1
            continue
        rows.sort(key=score, reverse=True)
        best, worst = rows[0], rows[-1]
        if score(best) == score(worst):
            skipped += 1
            continue
        if not args.keep_bad and not best.get("C"):
            skipped += 1
            continue
        pairs.append({
            "instruction": best["prompt"],
            "input": "",
            "chosen": best["raw_output"],
            "rejected": worst["raw_output"],
        })

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "dpo_pairs.json").open("w", encoding="utf-8") as f:
        json.dump(pairs, f, ensure_ascii=False, indent=1)
    info = {
        "dpo_pairs": {
            "file_name": "dpo_pairs.json",
            "formatting": "alpaca",
            "columns": {"prompt": "instruction", "chosen": "chosen", "rejected": "rejected"},
        }
    }
    (out_dir / "dataset_info.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"条件数 {len(groups)}，生成偏好对 {len(pairs)}，跳过 {skipped}")
    print(f"输出 {out_dir}/dpo_pairs.json")


if __name__ == "__main__":
    main()
