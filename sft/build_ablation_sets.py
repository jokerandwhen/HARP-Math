#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构造论文第 5.1 节的两组 SFT 对照数据：Prop 与 Joint-noana。

实际 RAJ-SFT 训练口径（`sft_last`，22,203 条，无重复）：
- Prop：只用 11,101 条条件命题记录，目标输出仍为「题干 + 解析 + 答案」；
- Joint-noana：用全部 22,203 条命题与解题记录，但命题任务只输出「题干 + 答案」，
  解题任务只输出「答案」，两者都不含解析。

输入为 SFT 混合集（与 sft_last 的 train.json / val.json 同格式，sharegpt messages）。
条件命题样本以 assistant 末尾的【命题结束】识别，数学解题样本以【解答结束】识别。

输出
    prop/train.json、prop/val.json、prop/dataset_info.json
    joint_noana/train.json、joint_noana/val.json、joint_noana/dataset_info.json

用法
    python build_ablation_sets.py --src sft_last --out .
"""
import argparse
import json
import os
import re

TAGS = {"role_tag": "role", "content_tag": "content",
        "user_tag": "user", "assistant_tag": "assistant"}
# 实际 RAJ-SFT 口径：Prop 只用条件命题记录，Joint-noana 用全部两类记录
EXPECT = {"train": {"prop": 11101, "joint_noana": 22203},
          "val": {"prop": 1055, "joint_noana": 2110}}


def info(name, fname):
    return {name: {"file_name": fname, "formatting": "sharegpt",
                   "columns": {"messages": "messages"}, "tags": TAGS}}


def split_assistant(text):
    """把 assistant 输出切成 (题干, 解析, 答案)；缺答案行返回 None。"""
    t = (text or "").strip()
    m = re.search(r"\n\s*答案[：:]\s*", t)
    if not m:
        return None
    head, ans = t[:m.start()], t[m.end():]
    ans = re.sub(r"\s*【(命题|解答)结束】\s*$", "", ans).strip()
    m2 = re.search(r"\n\s*解析[：:]\s*", head)
    if m2:
        stem, ana = head[:m2.start()], head[m2.end():]
    else:
        stem, ana = head, ""
    stem = re.sub(r"^题干[：:]\s*", "", stem.strip()).strip()
    return stem, ana.strip(), ans


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="sft_last", help="SFT 混合集目录")
    ap.add_argument("--out", default=".", help="输出根目录")
    args = ap.parse_args()

    infos = {"prop": {}, "joint_noana": {}}
    for split in ("train", "val"):
        rows = json.load(open(os.path.join(args.src, split + ".json"), encoding="utf-8"))
        prop, noana = [], []
        drop = {"prop": 0, "noana": 0}
        n_gen = n_solve = 0
        for r in rows:
            user, asst = r["messages"][0]["content"], r["messages"][1]["content"]
            is_gen = "【命题结束】" in asst
            is_solve = "【解答结束】" in asst
            if not is_gen and not is_solve:
                drop["prop"] += 1
                drop["noana"] += 1
                continue
            parsed = split_assistant(asst)
            if is_gen:
                n_gen += 1
                prop.append(r)                       # 题干 + 解析 + 答案，原样保留
            else:
                n_solve += 1
            if parsed is None:
                drop["noana"] += 1
                continue
            stem, _ana, ans = parsed
            if is_gen:
                body = "题干：%s\n答案：%s\n【命题结束】" % (stem, ans)
            else:
                body = "答案：%s\n【解答结束】" % ans
            noana.append({"id": r.get("id"), "messages": [
                {"role": "user", "content": user},
                {"role": "assistant", "content": body}]})
        unknown = len(rows) - n_gen - n_solve
        print("%s 共 %d 条（命题 %d / 解题 %d / 无法识别 %d）；Prop %d 条；Joint-noana %d 条（丢弃 %d）"
              % (split, len(rows), n_gen, n_solve, unknown, len(prop), len(noana), drop["noana"]))
        need = EXPECT[split]
        if len(prop) != need["prop"] or len(noana) != need["joint_noana"]:
            raise SystemExit("%s：Prop %d 条（应为 %d）、Joint-noana %d 条（应为 %d），"
                             "解析失败 %d 条；请先补齐训练数据的解析与答案"
                             % (split, len(prop), need["prop"], len(noana),
                                need["joint_noana"], drop["noana"]))

        for name, data in (("prop", prop), ("joint_noana", noana)):
            d = os.path.join(args.out, name)
            os.makedirs(d, exist_ok=True)
            json.dump(data, open(os.path.join(d, split + ".json"), "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            infos[name]["%s_%s" % (name, split)] = info(
                "%s_%s" % (name, split), split + ".json")["%s_%s" % (name, split)]

    for name, keys in infos.items():
        json.dump(keys, open(os.path.join(args.out, name, "dataset_info.json"), "w",
                             encoding="utf-8"), ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
