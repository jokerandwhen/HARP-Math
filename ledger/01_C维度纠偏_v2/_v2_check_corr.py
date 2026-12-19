# -*- coding: utf-8 -*-
r"""校验单个纠正输出文件是否与分片逐行对应、字段与取值合法

用法：
  python _v2_check_corr.py --shard _v2_work\rejudge_input\rejudge_qwen_part0.jsonl --out _v2_work\corrections\corr_qwen_part0.jsonl
"""
import json, sys, argparse

ALLOWED_FLAGS = {"generation_failure", "extraction_uncertain", "type_mismatch",
                 "truncated", "extra_question", "extra_answer", "extra_analysis"}
REASON_TYPES = {"answer_only", "ok", "impossible_premise", "false_proposition",
                "no_correct_option", "multi_correct_option", "unparseable",
                "unverifiable", "generation_failure", "other"}
BANNED = ["题干成立，各", "各条件与选项自洽", "单选题可定正确选项", "核验成立", "符合要求", "无法判断"]
FIELDS = ["backbone", "condition_id", "candidate_idx", "task", "new_C", "new_C_e",
          "err_patch", "flags_patch", "c_reason_type", "reason"]


def load(p):
    out = []
    with open(p, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                out.append(json.loads(line))
            except Exception as e:
                print("ERROR line %d JSON 解析失败: %s" % (i, e)); sys.exit(1)
    return out


ap = argparse.ArgumentParser()
ap.add_argument("--shard", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--partial", action="store_true", help="允许 out 行数少于 shard（中途自检）")
a = ap.parse_args()

shard = load(a.shard)
out = load(a.out)
errs = []

if len(out) != len(shard):
    if not (a.partial and len(out) < len(shard)):
        errs.append("行数不符：out=%d expected=%d" % (len(out), len(shard)))

for i, (s, o) in enumerate(zip(shard, out)):
    tag = "row %d(%s/%s)" % (i, o.get("condition_id"), o.get("candidate_idx"))
    if list(o.keys()) != FIELDS and set(o.keys()) != set(FIELDS):
        errs.append("%s 字段不符: %s" % (tag, list(o.keys())))
        continue
    if (s["backbone"], s["condition_id"], s["candidate_idx"]) != (o["backbone"], o["condition_id"], o["candidate_idx"]):
        errs.append("%s 与分片不同行（期望 %s/%s/%s）" % (tag, s["backbone"], s["condition_id"], s["candidate_idx"]))
    if o["task"] != s["task"]:
        errs.append("%s task 不符：%s" % (tag, o["task"]))
    if o["new_C"] is not None and o["new_C"] not in (0, 2):
        errs.append("%s new_C=%r 非法（只能 0/2/null）" % (tag, o["new_C"]))
    ce = (o["new_C_e"] or "").strip()
    if len(ce) < 15:
        errs.append("%s new_C_e 太短/为空：%r" % (tag, ce))
    for b in BANNED:
        if b in ce:
            errs.append("%s new_C_e 出现空话「%s」" % (tag, b))
    if len(ce) > 200:
        errs.append("%s new_C_e 过长(%d字)，压到 120 字内" % (tag, len(ce)))
    if s["task"] == "C0_rejudge":
        ep = o["err_patch"]
        if not isinstance(ep, str) or not ep.strip().startswith("C："):
            errs.append("%s C0_rejudge 必须给完整 err_patch 且以「C：」开头" % tag)
        elif "答案错" in ep and "不影响" not in ep and "不构成" not in ep:
            errs.append("%s err_patch 仍把 C 归因于答案错误，需改写" % tag)
    else:
        if o["err_patch"] is not None and not isinstance(o["err_patch"], str):
            errs.append("%s err_patch 类型错" % tag)
        if o["new_C"] != s["old_C"] and not str(o.get("reason") or "").startswith("CE_FILL_C_FIX"):
            errs.append("%s fill_C_e 改了分但 reason 未以 CE_FILL_C_FIX| 开头" % tag)
    fp = o["flags_patch"]
    if fp is not None:
        if not isinstance(fp, list) or any(x not in ALLOWED_FLAGS for x in fp):
            errs.append("%s flags_patch 非法：%r" % (tag, fp))
    if o["c_reason_type"] not in REASON_TYPES:
        errs.append("%s c_reason_type 非法：%r" % (tag, o["c_reason_type"]))
    if not (o.get("reason") or "").strip():
        errs.append("%s reason 为空" % tag)

if errs:
    print("FAIL %d 处问题：" % len(errs))
    for e in errs[:40]:
        print("  -", e)
    sys.exit(2)
print("OK n=%d" % len(out))
