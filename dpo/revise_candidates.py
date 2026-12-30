#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HVR-DPO 修订流程：选拒 → DeepSeek 4.1 Flash 修订 → GPT-6.1 Sol 复评 → 解析/答案核验。

对应论文 3.5 节"协同修订与复核"：每轮修订后重新做七维评价，并单独核验解析与答案
的正确性及其与题干的一致性；最多修订两轮。输出的修订稿 human 固定为"未核验"，
人工核验（2 名审核者）由后续人工流程完成，脚本不代替人工。

可靠性约定
- 候选筛选与 `build_final_pairs.py` 共用 `harp_checks.candidate_eligible`，
  要求 `repairable=True`，避免两个阶段选出不同候选；
- 每条修订完成即追加落盘，单条异常只记录该条失败，不影响同批其他结果；
- 复评的 API/JSON/字段校验有独立重试，技术失败不进入下一轮内容修订，
  该条件保留为失败、下次重试；
- 断点续跑同时校验规则指纹与输入指纹（提示词、目标属性、拒选原文、候选编号）。

环境变量
    CAND_SCORES     候选评分 JSONL（含 condition_id/candidate_idx/prompt/raw_output/targets）
    SELECTED        可选，dpo/select_conditions.py 输出的入选条件文件；给出时只修订其中列出的条件（按文件顺序）
    OUT             输出 revisions.jsonl，默认 revisions.jsonl
    REVISE_API      DeepSeek 兼容接口，默认 https://api.deepseek.com/chat/completions
    REVISE_MODEL    默认 deepseek-4.1-flash
    REVISE_KEY      修订模型 Key
    JUDGE_API_KEY / JUDGE_BASE_URL / JUDGE_MODEL / JUDGE_MAX_TOKENS  复评模型（同 eval_v4）
    CONCURRENCY     并发条件数，默认 8
    MAX_ROUNDS      最多内容修订轮数，默认 2
    JUDGE_TRIES     复评技术重试次数，默认 3
    EXPECT          预期条件数，默认 1500（仅提示，不阻断）

输出字段
    {"condition_id", "text", "rescore": {C,K,D,D_actual,R,M,S,U,C_e,err,flags},
     "answer_ok": bool, "analysis_ok": bool, "human": "未核验",
     "rejected_idx", "source_candidate_idx", "reason", "rounds", "verification",
     "revision_version", "input_sha256"}
失败记录写入 `<OUT>.failed.jsonl`，下次运行会自动重试这些条件。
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
from harp_checks import (DIMS, a5_user_message, atomic_jsonl, candidate_eligible,
                         complete_output, load_records, pool_index, type_of)
from eval_v4 import SYS as JUDGE_SYS, validate as validate_scores, with_d

REVISE_API = os.environ.get("REVISE_API", "https://api.deepseek.com/chat/completions")
REVISE_MODEL = os.environ.get("REVISE_MODEL", "deepseek-4.1-flash")
REVISE_KEY = os.environ.get("REVISE_KEY", os.environ.get("DEEPSEEK_API_KEY", ""))
KEY = os.environ.get("JUDGE_API_KEY", os.environ.get("DASHSCOPE_KEY", ""))
URL = os.environ.get("JUDGE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions")
MODEL = os.environ.get("JUDGE_MODEL", "gpt-6.1-sol")
MAX_TOKENS = int(os.environ.get("JUDGE_MAX_TOKENS", "32768"))
EXTRA_BODY = {"enable_thinking": True}
EXTRA_BODY.update(json.loads(os.environ.get("JUDGE_EXTRA_BODY", "{}")))
CONCURRENCY = int(os.environ.get("CONCURRENCY", "8"))
MAX_ROUNDS = int(os.environ.get("MAX_ROUNDS", "2"))
JUDGE_TRIES = int(os.environ.get("JUDGE_TRIES", "3"))
EXPECT = int(os.environ.get("EXPECT", "1500"))
LOCK = threading.Lock()

REVISE_SYS = """你是高中数学命题修订助手。请根据原命题条件和审核意见修订一道候选题。
1. 保持目标知识点、难度、数学核心素养、MATH任务类别和题型要求不变；针对已指出的缺陷修改题干、条件、选项或设问，不自行降低要求。
2. 优先保留原题中可用的数学对象与情境。补充遗漏的目标考查，修复数学错误、必要条件缺失或表意歧义；不能在原命题条件下可靠修复时，明确说明原因，不将未解决的题目标记为通过。
3. 独立求解修订后的题目，检查全部相关小问、选项、定义域、边界和退化情形；选择题核对正确选项数量，并同步修订解析与最终答案。
4. 题干、解析与答案须相互一致。不要仅改变答案而保留错误题干，也不要仅在解析中补充题目本身未要求的知识活动来冒充目标覆盖。
5. 依次输出“题干：”“解析：”“答案：”；另列修改说明，指出缺陷、对应修改与关键核验结果。修订版本提交虚拟教师复核，并按七维评价规则验收；不得将未经复核的版本自行标记为通过。"""

VERIFY_SYS = """你是高中数学题目核验员。给定题干、解析、答案及命题条件，独立复算后只输出 JSON：
{"answer_ok": true/false, "analysis_ok": true/false, "reason": "一句话依据"}
answer_ok 判断最终答案是否正确且完整；analysis_ok 判断解析是否正确、是否与题干和答案一致。
不要改写题目，不要输出 JSON 以外的文字。"""

VERSION = hashlib.sha256(json.dumps({
    "revise_sys": REVISE_SYS, "verify_sys": VERIFY_SYS, "judge_sys": JUDGE_SYS,
    "revise_model": REVISE_MODEL, "revise_api": REVISE_API,
    "judge_model": MODEL, "judge_url": URL, "judge_max_tokens": MAX_TOKENS,
    "extra_body": EXTRA_BODY, "max_rounds": MAX_ROUNDS, "implementation": 5,
}, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


class TechnicalError(RuntimeError):
    """复评接口或字段校验失败；不消耗内容修订轮数。"""


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def chat(url, key, model, messages, max_tokens, extra=None, tries=3, timeout=1800):
    body = {"model": model, "temperature": 0.0, "max_tokens": max_tokens, "messages": messages}
    if extra:
        body.update(extra)
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                         headers={"Content-Type": "application/json",
                                                  "Authorization": "Bearer " + key})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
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


def feedback(row):
    parts = ["%s=%s" % (k, row.get(k)) for k in DIMS if row.get(k) != 2]
    return "未达标维度：%s\n评审依据：%s\n缺陷说明：%s" % (
        "、".join(parts), row.get("C_e") or "", row.get("err") or "")


def evaluate(text, targets, type_req):
    """七维复评 + 解析/答案核验，带独立重试；失败抛 TechnicalError。"""
    body = json.dumps({"targets": targets, "type_requirement": type_req,
                       "raw_output": text, "generation_truncated": False}, ensure_ascii=False)
    why = "未尝试"
    for attempt in range(JUDGE_TRIES):
        try:
            judge, reasoning = chat(URL, KEY, MODEL,
                                    [{"role": "system", "content": JUDGE_SYS},
                                     {"role": "user", "content": body}], MAX_TOKENS, EXTRA_BODY)
            obj = parse_json(judge) or parse_json(reasoning)
            ok, why = validate_scores(obj)
            if not ok:
                raise ValueError("复评字段无效：%s" % why)
            verify, vreason = chat(URL, KEY, MODEL,
                                   [{"role": "system", "content": VERIFY_SYS},
                                    {"role": "user", "content": body}], 2048, EXTRA_BODY)
            v = parse_json(verify) or parse_json(vreason) or {}
            if not isinstance(v.get("answer_ok"), bool) or not isinstance(v.get("analysis_ok"), bool):
                raise ValueError("答案/解析核验字段缺失")
            return with_d(obj, targets), v["answer_ok"], v["analysis_ok"]
        except Exception as exc:  # noqa: BLE001
            why = "%s: %s" % (type(exc).__name__, str(exc)[:160])
            if attempt + 1 < JUDGE_TRIES:
                time.sleep(min(4 * (attempt + 1), 20))
    raise TechnicalError(why)


def change_note(text):
    """取 A.5 要求的“修改说明”段落，作为偏好对 reason 字段。"""
    t = (text or "").strip()
    m = re.search(r"修改说明\s*[：:]\s*", t)
    if not m:
        return ""
    note = t[m.end():]
    note = re.split(r"\n\s*【(?:命题|解答)结束】|^\s*【(?:命题|解答)结束】", note, maxsplit=1, flags=re.M)[0]
    return note.strip()


def revise(prompt, targets, rejected, rounds):
    """返回 (修订稿, 复评, answer_ok, analysis_ok, 轮数)；失败返回 (None, 原因, 轮数)。"""
    feedback_text = feedback(rejected)
    text = rejected["raw_output"]
    for used in range(1, rounds + 1):
        # 用户输入按论文附录 A.5 分四段：原命题条件 / 题型要求 / 原始候选完整输出 / 审核反馈
        user = a5_user_message(targets, prompt, text, feedback_text)
        content, _reasoning = chat(REVISE_API, REVISE_KEY, REVISE_MODEL,
                                   [{"role": "system", "content": REVISE_SYS},
                                    {"role": "user", "content": user}], 8192)
        text = (content or "").strip()
        if not complete_output(text):
            feedback_text += "\n上一轮输出缺少完整题干/解析/答案，请按三段式重写。"
            continue
        try:
            obj, answer_ok, analysis_ok = evaluate(text, targets, type_req)
        except TechnicalError as exc:
            # 题目尚未被可靠评价：停止本条件的后续内容修订，保留失败供下次重试
            return None, "复评技术失败：%s" % exc, used
        if all(obj[k] == 2 for k in DIMS) and answer_ok and analysis_ok:
            return (text, obj, answer_ok, analysis_ok, used), "", used
        feedback_text += "\n复评：%s；答案核验：%s；解析核验：%s。请继续修订。" % (
            json.dumps({k: obj[k] for k in DIMS}, ensure_ascii=False), answer_ok, analysis_ok)
    return None, "%d 轮内未通过" % rounds, rounds


def work(cid, rows):
    rejected = min(rows, key=lambda r: (sum(r[k] == 2 for k in DIMS), r["candidate_idx"]))
    targets = rejected.get("targets") or {}
    prompt = rejected.get("prompt") or ""
    m = type_of(prompt)
    if not targets or not m:
        return cid, None, "缺少 targets 或无法解析题型"
    src = {"condition_id": cid, "prompt": prompt, "targets": targets,
           "rejected_idx": rejected["candidate_idx"],
           "rejected_output": rejected["raw_output"], "type_requirement": m}
    out, why, used = revise(prompt, targets, rejected, MAX_ROUNDS)
    if out is None:
        return cid, None, why
    text, rescore, answer_ok, analysis_ok, _ = out
    return cid, {
        "condition_id": cid, "text": text,
        "rescore": {k: rescore.get(k) for k in DIMS + ("D_actual", "C_e", "err", "flags")},
        "answer_ok": answer_ok, "analysis_ok": analysis_ok, "human": "未核验",
        "rejected_idx": rejected["candidate_idx"],
        "source_candidate_idx": rejected["candidate_idx"],
        "reason": change_note(text),
        "rounds": used, "verification": "通过",
        "revision_version": VERSION, "input_sha256": digest(src),
    }, ""


def append_jsonl(stream, record):
    stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    stream.flush()


def main():
    if not REVISE_KEY or not KEY:
        sys.exit("缺少 REVISE_KEY / JUDGE_API_KEY")
    src = os.environ.get("CAND_SCORES", "cand_scores.jsonl")
    out_path = Path(os.environ.get("OUT", "revisions.jsonl"))
    fail_path = out_path.with_name(out_path.name + ".failed.jsonl")
    groups, _prompts = pool_index(load_records(src))
    selected_ids = None
    sel_path = os.environ.get("SELECTED", "").strip()
    if sel_path:
        selected_ids = [r["condition_id"] for r in load_records(sel_path)]
        if len(selected_ids) != len(set(selected_ids)):
            raise ValueError("Duplicate condition in SELECTED file: %s" % sel_path)
        missing = [cid for cid in selected_ids if cid not in groups]
        if missing:
            raise ValueError("SELECTED conditions not found in scoring file: %s" % missing[:5])
        groups = {cid: groups[cid] for cid in selected_ids}

    # 载入已有结果，仅保留规则与输入都匹配的记录；其余重做
    existing = {}
    if out_path.exists():
        for r in load_records(out_path):
            existing[r["condition_id"]] = r

    todo, reused, keep_ids = [], 0, set()
    ordered = sorted(groups.items())
    if selected_ids is not None:
        ordered = [(cid, groups[cid]) for cid in selected_ids]
    for cid, candidates in ordered:
        rows = [r for r in candidates.values() if candidate_eligible(r)]
        if len(candidates) != 5 or not rows:
            continue
        rejected = min(rows, key=lambda r: (sum(r[k] == 2 for k in DIMS), r["candidate_idx"]))
        prompt = rejected.get("prompt") or ""
        m = type_of(prompt)
        if not m:
            continue
        src_item = {"condition_id": cid, "prompt": prompt, "targets": rejected.get("targets") or {},
                    "rejected_idx": rejected["candidate_idx"],
                    "rejected_output": rejected["raw_output"], "type_requirement": m}
        old = existing.get(cid)
        if old and old.get("revision_version") == VERSION and old.get("input_sha256") == digest(src_item):
            reused += 1
            keep_ids.add(cid)
            continue
        todo.append((cid, rows))

    atomic_jsonl(out_path, sorted((existing[cid] for cid in keep_ids), key=lambda r: r["condition_id"]))
    print("条件池 %d，待修订 %d，沿用 %d" % (len(groups), len(todo), reused), flush=True)

    ok = 0
    with open(out_path, "a", encoding="utf-8", newline="\n") as fout, \
            open(fail_path, "a", encoding="utf-8", newline="\n") as ffail, \
            cf.ThreadPoolExecutor(max_workers=CONCURRENCY) as ex:
        futures = {ex.submit(work, cid, rows): cid for cid, rows in todo}
        for fut in cf.as_completed(futures):
            cid = futures[fut]
            try:
                cid, rec, why = fut.result()
            except Exception as exc:  # noqa: BLE001
                rec, why = None, "%s: %s" % (type(exc).__name__, str(exc)[:200])
            with LOCK:
                if rec:
                    append_jsonl(fout, rec)
                    ok += 1
                    print("OK", cid, flush=True)
                else:
                    append_jsonl(ffail, {"condition_id": cid, "reason": why,
                                         "time": datetime.now().isoformat(timespec="seconds")})
                    print("FAIL", cid, why, flush=True)

    total = reused + ok
    print("本次新增 %d，合计 %d 条 -> %s" % (ok, total, out_path))
    if total != EXPECT:
        print("提示：%d 条，论文预算是 %d；失败条件已写入 %s，可重跑续做，"
              "不得把未完成项标为已核验。" % (total, EXPECT, fail_path))


if __name__ == "__main__":
    main()
