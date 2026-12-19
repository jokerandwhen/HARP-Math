# -*- coding: utf-8 -*-
"""v2 第1步（正式）：生成裁剪后的重判分片 + 全文字典 + 规范所需的统计
分片只保留判定 C 所需最小信息：题干/选项全文 + 解析开头 + 旧判据。
"""
import json, os, glob, re, collections

PKG = r"C:\path\to\HARP\HARP_DPO补评任务包_20261204"
ROOT = r"C:\path\to\HARP"
DATA = os.path.join(ROOT, "_harp_work", "HARP_偏好对构建包_2026-11-28", "01_数据")
MERGED = os.path.join(PKG, "merged")
WORK = os.path.join(PKG, "_v2_work")
INP = os.path.join(WORK, "rejudge_input")
TXT = os.path.join(WORK, "text")
os.makedirs(INP, exist_ok=True)
os.makedirs(TXT, exist_ok=True)

ANS = re.compile(r"答案|解析|所给解答|参考解答|解答|原文解析")
ERR = re.compile(r"错|不符|不对|矛盾|偏差|与.{0,6}不一致|实际为|应为|给出")

def load_jsonl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]

def load_dir(d):
    out = {}
    for f in sorted(glob.glob(os.path.join(PKG, d, "chunk_*.jsonl"))):
        for line in open(f, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                out[(r["condition_id"], r["candidate_idx"])] = r
    return out

text = {"qwen": {}, "granite": {}, "llama": {}}
for r in load_jsonl(os.path.join(DATA, "候选池_27410.jsonl")):
    text["qwen"][(r["condition_id"], r["candidate_idx"])] = r
text["qwen"].update(load_dir("queue"))
text["granite"].update(load_dir("queue_granite"))
text["granite"].update(load_dir("queue_granite_missing"))
text["llama"].update(load_dir("queue_llama"))
text["llama"].update(load_dir("queue_llama_missing"))

SPLIT = re.compile(r"\n\s*(?:解析|答案|解答)\s*[:：]")
def split_raw(raw):
    raw = raw or ""
    m = SPLIT.search(raw)
    if m:
        return raw[:m.start()].strip(), raw[m.end():].strip()
    return raw.strip(), ""

report = {}
for bb in ["qwen", "granite", "llama"]:
    rows = load_jsonl(os.path.join(MERGED, "merged_%s_7505.jsonl" % bb))
    susp = [r for r in rows if r.get("C") == 0 and ANS.search((r.get("C_e") or "") + " ‖ " + (r.get("err") or "")) and ERR.search((r.get("C_e") or "") + " ‖ " + (r.get("err") or ""))]
    empty = [r for r in rows if not (r.get("C_e") or "").strip()]
    items, seen = [], set()
    for r in susp + empty:
        k = (r["condition_id"], r["candidate_idx"])
        if k in seen:
            continue
        seen.add(k)
        t = text[bb][k]
        stem, tail = split_raw(t.get("raw_output"))
        items.append({
            "task": "C0_rejudge" if r.get("C") == 0 else "fill_C_e",
            "backbone": bb, "condition_id": k[0], "candidate_idx": k[1],
            "question_type": (t.get("targets") or {}).get("question_type"),
            "targets_D": (t.get("targets") or {}).get("D"),
            "targets": t.get("targets"),
            "stem": stem,
            "analysis_head": tail[:500],
            "has_answer": bool(re.search(r"答案\s*[:：]", t.get("raw_output") or "")),
            "has_analysis": bool(re.search(r"解析\s*[:：]", t.get("raw_output") or "")),
            "truncated": bool(t.get("truncated")),
            "old_C": r.get("C"), "old_C_e": r.get("C_e"), "old_err": r.get("err"),
            "old_flags": r.get("flags"),
        })
    report[bb] = dict(c0_susp=len(susp), fill=len(empty), tasks=len(items))
    items.sort(key=lambda x: (x["condition_id"], x["candidate_idx"]))
    # 分片 ≤70 行
    n = 70
    parts = [items[i:i + n] for i in range(0, len(items), n)]
    for i, part in enumerate(parts):
        p = os.path.join(INP, "rejudge_%s_part%d.jsonl" % (bb, i))
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            for x in part:
                f.write(json.dumps(x, ensure_ascii=False) + "\n")
    print(bb, report[bb], "parts", [len(p) for p in parts])

json.dump(report, open(os.path.join(WORK, "probe_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

# 全文字典，供 show 工具检索
for bb in text:
    with open(os.path.join(TXT, "%s_full.jsonl" % bb), "w", encoding="utf-8", newline="\n") as f:
        for (cid, idx), r in text[bb].items():
            f.write(json.dumps({"condition_id": cid, "candidate_idx": idx,
                                "prompt": r.get("prompt"), "raw_output": r.get("raw_output")},
                               ensure_ascii=False) + "\n")
print("done")
