#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 SFT 训练集从「题干+答案」两段式改造成「题干+解析+答案」三段式。

论文表 9 中，RAJ-SFT 阶段的数学内容整理与解析补全由 GLM-5.3 完成，因此默认调用
智谱接口；早期批次曾用 DeepSeek，可通过 SFT_API / SFT_JUDGE_MODEL 覆盖以复现。

背景：原 train.json 共 11125 条，其中仅 2.1% 含解析，模型因此学到"直接报答案"，
推理能力被压制（能成题正确率 87% -> 68.6%）。同时训练 prompt 是两段式，
评测 prompt 是三段式，分布不匹配。

本脚本：
1. 把 user prompt 结尾替换成评测用的三段式模板（与 eval/eval120_conditions.jsonl 逐字一致）
2. 调用 GLM-5.3 为每条补写分步解析
3. 校验解析推出的答案必须与原有答案一致，不一致则丢弃
4. 输出 sharegpt 格式的新训练集

用法:
    set ZHIPU_API_KEY=xxx
    python build_sft_reasoned.py --limit 1000 --out sft_reasoned_v2/train_pilot1000.json
    python build_sft_reasoned.py --out sft_reasoned_v2/train.json      # 全量
"""
import argparse
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

API = os.environ.get("SFT_API", "https://open.bigmodel.cn/api/paas/v4/chat/completions")
MODEL = os.environ.get("SFT_JUDGE_MODEL", "glm-5.3")
SRC = Path("HARP_Math_Handoff_20261107/outputs/03_sft/train.json")

# 与 eval/eval120_conditions.jsonl 的评测模板逐字一致
TAIL_TWO = """仅按“题干：……
答案：……”两段输出，不另设解析字段。"""
TAIL_THREE = """只生成一道题，按“题干：……
解析：……
答案：……”三段输出：先给完整题干，再给必要的计算或论证，最后给出全部最终答案。不要追加题目、点评或对话。全部内容完成后，另起一行输出【命题结束】，然后立即停止；不得在解析或最终答案之前输出结束标记。"""

SYSTEM = (
    "你是资深高中数学教师。用户会给你一道题的完整题干与标准答案，"
    "请写出严谨、可验证的分步解析，使读者能顺着解析自然得出该答案。\n"
    "硬性要求：\n"
    "1. 不得修改题干，不得修改答案。\n"
    "2. 解析必须逐步推导，写出关键中间结果，不能只给结论。\n"
    "3. 数学表达式用 $...$ 包裹。\n"
    "4. 不要重复输出题干，不要出现“解析：”前缀，不要出现最终“答案：”行。\n"
    "5. 若原题信息不足以推出该答案，只输出 NO_SOLUTION。\n"
    "6. 不超过 500 字。"
)

MUTEX = threading.Lock()
STATS = {"ok": 0, "drop_answer": 0, "no_solution": 0, "err": 0, "short": 0}
ERR_LOG = Path("sft_reasoned_errors.log")


def ask(key, stem, answer, timeout=180):
    body = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": "【题干】\n%s\n\n【标准答案】\n%s" % (stem, answer)},
        ],
        "temperature": 0.2,
        "max_tokens": 2048,
    }
    req = urllib.request.Request(
        API, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.loads(r.read())
    if d["choices"][0].get("finish_reason") != "stop":
        raise ValueError("TRUNCATED")
    return d["choices"][0]["message"]["content"].strip()


def split_qa(text):
    """把 assistant 原文切成 (题干, 答案)。"""
    t = text.strip()
    m = re.search(r"\n\s*答案[：:]", t)
    if not m:
        return None, None
    stem = t[:m.start()].strip()
    ans = t[m.end():].strip()                      # 保留完整答案（可多行）
    ans = re.sub(r"\s*【命题结束】\s*$", "", ans).strip()
    stem = re.sub(r"^题干[：:]\s*", "", stem)
    if not stem or not ans:
        return None, None
    return stem, ans


def norm(x):
    return re.sub(r"[\s$，,。；;]+", "", x).lower()


def answer_consistent(analysis, answer):
    """解析里若显式给出结论选项，必须与答案一致。"""
    a = norm(answer)
    hits = re.findall(r"(?:故选|应选|选)\s*([A-D])", analysis)
    if hits:
        if len(set(hits)) > 1:
            return False, "MULTI_CHOICE"
        if norm(hits[0]) != a and a in "abcd":
            return False, "CHOICE_MISMATCH"
    # 数值型答案：解析末尾 400 字必须出现该数值（按数值边界匹配，避免 "1" 命中 "21"）
    if a and not re.fullmatch(r"[a-d]", a) and len(a) <= 40:
        tail = norm(analysis[-400:])
        pat = r"(?<![\d.])" + re.escape(a) + r"(?![\d.])"
        if not re.search(pat, tail):
            return False, "VALUE_MISSING"
    return True, ""


def build_prompt(user):
    # 论文 A.1 使用“数学核心素养：”，旧数据写成“数学素养：”，这里统一
    user = re.sub(r"数学素养\s*(?=[：:])", "数学核心素养", user)
    if TAIL_TWO in user:
        return user.replace(TAIL_TWO, TAIL_THREE)
    return user


def work(item, key):
    idx, rec = item
    msgs = rec["messages"]
    user, asst = msgs[0]["content"], msgs[1]["content"]
    stem, ans = split_qa(asst)
    if stem is None:
        with MUTEX:
            STATS["short"] += 1
        return None
    new_user = build_prompt(user)
    for attempt in range(3):
        try:
            ana = ask(key, stem, ans)
            if "NO_SOLUTION" in ana:
                with MUTEX:
                    STATS["no_solution"] += 1
                return None
            ana = re.sub(r"^解析[：:]\s*", "", ana)
            if len(ana) < 40:
                with MUTEX:
                    STATS["short"] += 1
                return None
            good, why = answer_consistent(ana, ans)
            if not good:
                with MUTEX:
                    STATS["drop_answer"] += 1
                with MUTEX, ERR_LOG.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"id": rec.get("id"), "why": why,
                                        "ans": ans, "ana": ana[:200]},
                                       ensure_ascii=False) + "\n")
                return None
            out = {
                "id": rec.get("id"),
                "messages": [
                    {"role": "user", "content": new_user},
                    {"role": "assistant",
                     "content": "题干：%s\n解析：%s\n答案：%s\n【命题结束】" % (stem, ana, ans)},
                ],
            }
            with MUTEX:
                STATS["ok"] += 1
                if STATS["ok"] % 50 == 0:
                    print("OK %d  %s" % (STATS["ok"], STATS), flush=True)
            return out
        except Exception as e:
            msg = repr(e)[:120]
            with MUTEX, ERR_LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"id": rec.get("id"), "err": msg},
                                   ensure_ascii=False) + "\n")
            time.sleep(5 if ("429" in msg or "Too Many" in msg) else 2)
    with MUTEX:
        STATS["err"] += 1
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--concurrency", type=int, default=30)
    ap.add_argument("--out", default="sft_reasoned_v2/train_pilot1000.json")
    args = ap.parse_args()

    key = (os.environ.get("SFT_API_KEY")
           or os.environ.get("ZHIPU_API_KEY", "")).strip()
    if not key:
        raise SystemExit("缺少 ZHIPU_API_KEY（或 SFT_API_KEY）")

    rows = json.load(SRC.open(encoding="utf-8"))
    if args.limit:
        rows = rows[:args.limit]
    items = list(enumerate(rows))
    print("total", len(items), flush=True)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    results = []
    with ThreadPoolExecutor(max_workers=args.concurrency) as ex:
        for r in ex.map(lambda x: work(x, key), items):
            if r:
                results.append(r)

    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    kept = len(results)
    print("\n保留 %d / %d = %.1f%%" % (kept, len(items), 100.0 * kept / max(1, len(items))))
    print("统计", STATS)
    print("输出", out_path)


if __name__ == "__main__":
    main()
