"""Shared input validation and atomic writers. No model or API dependencies."""
import json
import os
import re
import tempfile
from pathlib import Path

DIMS = ("C", "K", "D", "R", "M", "S", "U")
REVIEWERS_MIN = 2   # 论文 3.5 节：全部修订版本由 2 名审核者人工核验
TYPE_RE = re.compile(r"一道高中数学\s*(选择题|填空题|解答题)")
# 条件提示中由外部 targets 结构承载的行（输出格式等其他约束保留在“题型要求”中）
_COND_LINE_RE = re.compile(
    r"^\s*(?:请为我生成一道高中数学|知识点\s*[：:]|难度\s*[：:]|数学核心素养\s*[：:]|数学素养\s*[：:]|MATH任务类别\s*[：:])"
)


def type_of(prompt):
    m = TYPE_RE.search(prompt or "")
    return m.group(1) if m else None


def _text(value):
    if isinstance(value, (list, tuple)):
        return "、".join(str(x) for x in value)
    return "" if value is None else str(value)


def condition_text(targets):
    """论文 A.3 / A.5 的“命题条件”文本：知识点K、目标难度D、数学核心素养R、MATH任务类别M。"""
    targets = targets or {}
    return ("知识点K：%s\n目标难度D：%s\n数学核心素养R：%s\nMATH任务类别M：%s" % (
        _text(targets.get("K")), _text(targets.get("D")),
        _text(targets.get("R")), _text(targets.get("M"))))


def type_requirement_text(prompt):
    """论文 A.3 / A.5 的“题型要求”文本：实际题型 + 原提示中的其他输出约束。"""
    qtype = type_of(prompt)
    if not qtype:
        return None
    other = [ln.strip() for ln in (prompt or "").splitlines()
             if ln.strip() and not _COND_LINE_RE.search(ln)]
    body = "\n".join(other).strip()
    return qtype + ("；" + body if body else "")


def a3_user_message(targets, prompt, raw_output, condition_id, candidate_id):
    """按论文附录 A.3 组织候选评价的用户输入（文本字段）。"""
    return ("命题条件：\n%s\n题型要求：\n%s\n候选标识：condition_id=%s；candidate_id=%s\n"
            "候选完整输出：\n%s\n"
            "请逐维返回评分、缺陷位置与依据，并单独列出解析或答案错误及修订建议。"
            % (condition_text(targets), type_requirement_text(prompt),
               condition_id, candidate_id, raw_output))


def a5_user_message(targets, prompt, text, feedback_text):
    """按论文附录 A.5 组织候选修订的用户输入（命题条件 / 题型要求 / 原始输出 / 审核反馈）。"""
    return ("原命题条件：\n%s\n\n题型要求：\n%s\n\n原始候选完整输出：\n%s\n\n审核反馈：\n%s\n\n"
            "请保持命题条件不变，修复已指出的问题，返回完整题干、解析、答案及修改说明。"
            % (condition_text(targets), type_requirement_text(prompt), text, feedback_text))


def reviewer_names(value):
    """把 reviewer/reviewers 统一成姓名列表，支持字符串、顿号/逗号分隔与列表。"""
    if isinstance(value, (list, tuple)):
        names = [str(x).strip() for x in value]
    elif isinstance(value, str):
        names = [x.strip() for x in re.split(r"[,，、;；/]", value)]
    else:
        names = []
    return [n for n in names if n]


def reviewers_ok(value):
    return len(set(reviewer_names(value))) >= REVIEWERS_MIN



def load_records(path):
    text = Path(path).read_text(encoding="utf-8-sig").strip()
    if not text:
        return []
    rows = json.loads(text) if text.startswith("[") else [json.loads(l) for l in text.splitlines() if l.strip()]
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        raise ValueError("Input must contain JSON objects: %s" % path)
    return rows


def atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def atomic_json(path, data):
    atomic_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def atomic_jsonl(path, rows):
    atomic_text(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def score_ok(value, dimension):
    return type(value) is int and value in ((0, 2) if dimension in ("C", "S", "U") else (0, 1, 2))


def candidate_eligible(row):
    """Shared eligibility used by revision and final pair construction.

    A candidate can be selected as rejected only when it is valid, explicitly
    marked as repairable, all seven scores are determinable, and at least one
    dimension is below 2. Requiring repairable=True keeps the two stages from
    choosing different source candidates.
    """
    scores = {k: row.get(k) for k in DIMS}
    if any(not score_ok(scores[k], k) for k in DIMS):
        return False
    if not any(scores[k] != 2 for k in DIMS):
        return False
    if row.get("valid") is not True:
        return False
    return row.get("repairable") is True


def prompt_of(pair):
    messages = pair.get("conversations") or []
    if not messages or not isinstance(messages[0].get("value"), str) or not messages[0]["value"].strip():
        raise ValueError("Missing generation prompt")
    return messages[0]["value"]


def complete_output(text):
    """Require nonempty statement, rationale and answer; retain original text unchanged."""
    if not isinstance(text, str) or not text.strip():
        return False
    text = re.sub(r"【(?:命题|解答)结束】\s*$", "", text.strip()).strip()
    # Published prompts use line-delimited Chinese labels; English equivalents are accepted.
    analysis = re.search(r"(?im)^\s*(?:解析|解题过程|solution rationale|rationale|analysis|e)\s*[：:]\s*", text)
    answer = re.search(r"(?im)^\s*(?:答案|final answer|answer|a)\s*[：:]\s*", text)
    if not analysis or not answer or answer.start() <= analysis.end():
        return False
    stem = re.sub(r"(?i)^\s*(?:题干|题目|problem statement|question|q)\s*[：:]\s*", "", text[:analysis.start()]).strip()
    return bool(stem and text[analysis.end():answer.start()].strip() and text[answer.end():].strip())


def revision_ok(revision, text_key="text", review=None):
    scores = revision.get("rescore") or revision.get("revision_rescore") or {}
    if any(not score_ok(scores.get(k), k) or scores[k] != 2 for k in DIMS):
        return False, "复评七维未全达标"
    for key, name in (("answer_ok", "答案"), ("analysis_ok", "解析")):
        value = revision.get(key, scores.get(key))
        if value is not True and value != "正确":
            return False, name + "未通过"
    if not complete_output(revision.get(text_key)):
        return False, "优选须含非空题干、解析和答案"
    human = review if review is not None else revision.get("human")
    if isinstance(human, dict):
        result = human.get("result")
        reviewer = human.get("reviewer") or human.get("reviewers")
    else:
        result = human
        reviewer = revision.get("reviewer") or revision.get("reviewers")
    if result is not True and result != "通过":
        return False, "人工未通过"
    if not reviewers_ok(reviewer):
        return False, "人工核验人不足 2 名"
    return True, ""


def pool_index(rows):
    """Check unique candidate IDs and consistent prompts within each condition."""
    groups, prompts = {}, {}
    for r in rows:
        cid, idx = r["condition_id"], r["candidate_idx"]
        if type(idx) is not int:
            raise ValueError("candidate_idx must be an integer: %r" % idx)
        prompt = r.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Missing prompt: %s" % cid)
        if cid in prompts and prompts[cid] != prompt:
            raise ValueError("Different prompts under condition %s" % cid)
        prompts[cid] = prompt
        group = groups.setdefault(cid, {})
        if idx in group:
            raise ValueError("Duplicate candidate: %s / %s" % (cid, idx))
        group[idx] = r
    return groups, prompts


def main_condition_ids(main, groups, prompts, expected):
    if len(main) != expected:
        raise ValueError("Main preference count %d != %d" % (len(main), expected))
    by_prompt = {}
    for cid, prompt in prompts.items():
        key = prompt.strip()
        if key in by_prompt and by_prompt[key] != cid:
            raise ValueError("Prompt maps to multiple condition IDs")
        by_prompt[key] = cid
    ids = []
    for pair in main:
        prompt = prompt_of(pair)
        cid = pair.get("condition_id")
        if cid is None:
            cid = by_prompt.get(prompt.strip())
        if cid not in groups or prompts[cid].strip() != prompt.strip():
            raise ValueError("Main condition is absent or its prompt differs: %r" % cid)
        if cid in ids:
            raise ValueError("Repeated main condition: %r" % cid)
        if len(groups[cid]) != 5:
            raise ValueError("Condition %s must have exactly five original candidates" % cid)
        ids.append(cid)
    return ids
