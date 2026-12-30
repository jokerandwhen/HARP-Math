#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""候选七维评分：把生成结果转成 cand_scores.jsonl，并产出 valid / repairable。

论文 3.5 节的候选评价由 GPT-6.1 Sol 完成。本脚本在 A.3 评审提示的基础上，额外要求
两个布尔字段，供后续修订与最终构对共用同一套筛选口径：

    valid      输出是否完整、可被可靠评审（空输出、无法识别任务时为 false）
    repairable 在保持目标属性与题型不变的前提下，是否可修订出达标版本

输入 cand_raw.jsonl 每行至少包含：
    condition_id, candidate_idx, prompt, raw_output, targets

输出 cand_scores.jsonl 每行：
    condition_id, candidate_idx, prompt, raw_output, targets,
    C, K, D, D_actual, R, M, S, U, C_e, err, flags, valid, repairable

环境变量
    CAND_RAW        候选生成 JSONL，默认 cand_raw.jsonl
    OUT             输出，默认 cand_scores.jsonl
    JUDGE_API_KEY / JUDGE_BASE_URL / JUDGE_MODEL / JUDGE_MAX_TOKENS  同 eval_v4
    CONCURRENCY     并发候选数，默认 16
    JUDGE_TRIES     单条重试次数，默认 3

断点续跑按候选指纹与规则指纹校验；技术失败写入 `<OUT>.failed.jsonl`，下次自动重试。
"""
import concurrent.futures as cf
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))
from harp_checks import DIMS, atomic_jsonl, load_records, score_ok
from eval_v4 import SYS as JUDGE_SYS, with_d

KEY = os.environ.get("JUDGE_API_KEY", os.environ.get("DASHSCOPE_KEY", ""))
URL = os.environ.get("JUDGE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions")
MODEL = os.environ.get("JUDGE_MODEL", "gpt-6.1-sol")
MAX_TOKENS = int(os.environ.get("JUDGE_MAX_TOKENS", "32768"))
EXTRA_BODY = {"enable_thinking": True}
EXTRA_BODY.update(json.loads(os.environ.get("JUDGE_EXTRA_BODY", "{}")))
CONCURRENCY = int(os.environ.get("CONCURRENCY", "16"))
TRIES = int(os.environ.get("JUDGE_TRIES", "3"))
LV = {"L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}
# 与 eval_v4.TYPE_RE 一致：从完整命题提示中抽出实际题型，作为 type_requirement 传给评审
TYPE_RE = re.compile(r"一道高中数学\s*(选择题|填空题|解答题)")
REQ = ("C", "K", "D_actual", "R", "M", "S", "U", "C_e", "err", "flags", "valid", "repairable")
LOCK = threading.Lock()

CAND_REVIEW_SYS = """你是高中数学命题审核员。你的任务是检查候选题是否满足给定教学条件，并为后续修订提供具体缺陷依据。
1. 以外部给定的知识点K、难度D、数学核心素养R、MATH任务类别M及题型要求为准，逐项检查，不用候选文本自述的属性代替目标。
2. 按论文七维量表分别判断K、D、R、M、C、S、U。K、R、M须核对全部目标；D先判断实际难度，再与目标比较；各维独立评分，无法可靠判断时记null。
3. 先独立求解或核验题干、全部小问与选项。C只评价题面数学成立性；另行核验附加解析与答案，分别记录其中的错误，不能将二者混为一项。
4. 对每个未达标或未决项，指出原文位置、具体问题及可核验的依据。对可以修复的问题给出修改建议；题面严重缺损或无法可靠判定时说明原因，不擅自补全后再评分。
5. 只输出逐维评分、缺陷依据、解析与答案核验意见及修订建议，不改写候选题，不替命题模型生成新题。"""

SYS = (
    CAND_REVIEW_SYS
    + "\n\n以下为七维评价的共同规则、各维量表与输出要求。\n\n"
    + JUDGE_SYS
    + """

【候选评审附加字段】除上述七维字段外，还必须输出：
valid：候选输出是否完整、是否可被可靠评审（布尔值；空输出或无法识别实际任务时为 false）。
repairable：在保持目标知识点、难度、数学核心素养、MATH 任务类别与题型不变的前提下，是否可以通过修改题干、条件、选项或设问得到达标版本（布尔值；题面严重缺损或与目标无关时为 false）。

【候选评审输出】只输出一个 JSON，不要 Markdown；字段为上文七维字段（C、K、D、D_actual、R、M、S、U、C_e、err、flags）外加 valid 与 repairable 两个布尔字段。"""
)

VERSION = hashlib.sha256(json.dumps({
    "sys": SYS, "model": MODEL, "url": URL, "max_tokens": MAX_TOKENS,
    "extra_body": EXTRA_BODY, "implementation": 2,
}, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def chat(msgs, tries=TRIES):
    body = {"model": MODEL, "temperature": 0.0, "max_tokens": MAX_TOKENS, "messages": msgs}
    body.update(EXTRA_BODY)
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(URL, data=json.dumps(body).encode("utf-8"),
                                         headers={"Content-Type": "application/json",
                                                  "Authorization": "Bearer " + KEY})
            with urllib.request.urlopen(req, timeout=1800) as resp:
                data = json.loads(resp.read())
            message = data["choices"][0].get("message") or {}
            return message.get("content") or "", message.get("reasoning_content") or ""
        except Exception as exc:  # noqa: BLE001
            last = exc
            if attempt + 1 < tries:
                time.sleep(min(4 * (attempt + 1), 20))
    raise RuntimeError("API failed: %s" % last)


def parse_json(text):
    i, j = (text or "").find("{"), (text or "").rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        obj = json.loads(text[i:j + 1])
        return obj if isinstance(obj, dict) else None
    except ValueError:
        return None


def validate(obj):
    if not isinstance(obj, dict):
        return False, "未解析出 JSON"
    missing = [k for k in REQ if k not in obj]
    if missing:
        return False, "缺字段:" + ",".join(missing)
    for k in ("C", "S", "U"):
        if obj[k] is not None and not score_ok(obj[k], k):
            return False, "%s=%r 越界" % (k, obj[k])
    for k in ("K", "R", "M"):
        if obj[k] is not None and not score_ok(obj[k], k):
            return False, "%s=%r 越界" % (k, obj[k])
    if obj["D_actual"] is not None and obj["D_actual"] not in LV:
        return False, "D_actual 越界"
    if not isinstance(obj["valid"], bool) or not isinstance(obj["repairable"], bool):
        return False, "valid/repairable 必须为布尔值"
    if not isinstance(obj["flags"], list):
        return False, "flags 不是数组"
    return True, ""


def score_one(row):
    cid, idx = row["condition_id"], int(row["candidate_idx"])
    targets = row.get("targets")
    prompt = row.get("prompt") or ""
    raw = (row.get("raw_output") or "").strip()
    if not isinstance(targets, dict) or "D" not in targets:
        return cid, idx, None, "缺少 targets（含 D）"
    if not prompt.strip():
        return cid, idx, None, "缺少 prompt"
    m = TYPE_RE.search(prompt)
    if not m:
        return cid, idx, None, "无法从 prompt 解析题型（选择题/填空题/解答题）"
    type_req = m.group(1)
    if not raw:
        return cid, idx, {
            "condition_id": cid, "candidate_idx": idx, "prompt": prompt,
            "raw_output": "", "targets": targets,
            **{k: None for k in ("C", "K", "D", "D_actual", "R", "M", "S", "U")},
            "C_e": "", "err": "空输出，未评分", "flags": ["generation_failure"],
            "valid": False, "repairable": False,
            "score_version": VERSION, "input_sha256": digest({"cid": cid, "idx": idx, "raw": raw}),
        }, ""
    # 与 eval_v4.run 一致：type_requirement 只传题型（选择题/填空题/解答题），不传整条 prompt
    body = json.dumps({"targets": targets, "type_requirement": type_req,
                       "raw_output": raw, "generation_truncated": bool(row.get("truncated"))},
                      ensure_ascii=False)
    why = "未尝试"
    for attempt in range(TRIES):
        try:
            content, reasoning = chat([{"role": "system", "content": SYS},
                                       {"role": "user", "content": body}])
            obj = parse_json(content) or parse_json(reasoning)
            ok, why = validate(obj)
            if not ok:
                raise ValueError(why)
            obj = with_d(obj, targets)
            return cid, idx, {
                "condition_id": cid, "candidate_idx": idx, "prompt": prompt,
                "raw_output": raw, "targets": targets,
                **{k: obj.get(k) for k in DIMS + ("D_actual", "C_e", "err", "flags",
                                                  "valid", "repairable")},
                "score_version": VERSION,
                "input_sha256": digest({"cid": cid, "idx": idx, "raw": raw}),
            }, ""
        except Exception as exc:  # noqa: BLE001
            why = "%s: %s" % (type(exc).__name__, str(exc)[:160])
            if attempt + 1 < TRIES:
                time.sleep(min(4 * (attempt + 1), 20))
    return cid, idx, None, why


def main():
    if not KEY:
        sys.exit("缺少 JUDGE_API_KEY")
    src = Path(os.environ.get("CAND_RAW", "cand_raw.jsonl"))
    out_path = Path(os.environ.get("OUT", "cand_scores.jsonl"))
    fail_path = out_path.with_name(out_path.name + ".failed.jsonl")

    rows = load_records(src)
    keys = [(r["condition_id"], int(r["candidate_idx"])) for r in rows]
    if len(set(keys)) != len(keys):
        raise ValueError("cand_raw 中存在重复的 (condition_id, candidate_idx)")

    existing = {}
    if out_path.exists():
        for r in load_records(out_path):
            existing[(r["condition_id"], int(r["candidate_idx"]))] = r

    todo, keep = [], []
    for r in rows:
        key = (r["condition_id"], int(r["candidate_idx"]))
        h = digest({"cid": key[0], "idx": key[1], "raw": (r.get("raw_output") or "").strip()})
        old = existing.get(key)
        if old and old.get("score_version") == VERSION and old.get("input_sha256") == h:
            keep.append(old)
        else:
            todo.append(r)

    atomic_jsonl(out_path, sorted(keep, key=lambda r: (r["condition_id"], r["candidate_idx"])))
    print("候选 %d，待评分 %d，沿用 %d" % (len(rows), len(todo), len(keep)), flush=True)

    ok = 0
    with open(out_path, "a", encoding="utf-8", newline="\n") as fout, \
            open(fail_path, "a", encoding="utf-8", newline="\n") as ffail, \
            cf.ThreadPoolExecutor(max_workers=CONCURRENCY) as ex:
        futures = [ex.submit(score_one, r) for r in todo]
        for fut in cf.as_completed(futures):
            try:
                cid, idx, rec, why = fut.result()
            except Exception as exc:  # noqa: BLE001
                cid, idx, rec, why = "?", -1, None, "%s: %s" % (type(exc).__name__, str(exc)[:200])
            with LOCK:
                if rec:
                    fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    fout.flush()
                    ok += 1
                else:
                    ffail.write(json.dumps({"condition_id": cid, "candidate_idx": idx,
                                            "reason": why,
                                            "time": datetime.now().isoformat(timespec="seconds")},
                                           ensure_ascii=False) + "\n")
                    ffail.flush()
    total = len(keep) + ok
    print("本次新增 %d，合计 %d / %d -> %s" % (ok, total, len(rows), out_path))
    if total != len(rows):
        print("提示：失败项见 %s，可重跑续做" % fail_path)


if __name__ == "__main__":
    main()
