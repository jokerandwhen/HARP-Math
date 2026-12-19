#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 1,501 条台账导出为最终 1,500 对：先按优选保留标准筛选，再合并人工核验。

背景：台账按历史批次 1,501 条构建，发布数据为 1,500 条（删除最后一条条件后逐条验收）。
本脚本负责最后一步：裁剪到 1,500、逐条校验保留标准、导出可交付版本。

输入
    台账_逐对/ledger_{bb}_1501.jsonl        现有台账（每骨干 1,501 条，含 revision_rescore）
    候选池_QWEN/LLAMA/GRANITE.jsonl        各骨干自己的候选池（论文表 10）
                                           Qwen/Llama 5,482 条件、27,410 行；
                                           Granite 5,450 条件、27,250 行
    人工核验.csv                           列：pair_id,result,reviewer,note
                                            result ∈ 通过 / 需修改 / 未核验
                                            reviewer 必须为 2 名审核者（顿号或逗号分隔）
输出
    final/pairs_{bb}_1500.jsonl             训练用偏好对
    final/ledger_{bb}_1500.csv              台账（含复评结论与人工核验列）
    final/summary.json                      各骨干计数与各环节淘汰数

保留标准（论文 3.5 节）
    - rejected 必须逐字等于本骨干候选池中同 (condition_id, rejected_idx) 的原始输出；
    - revision_rescore 七维全部为 2；
    - answer_ok、analysis_ok 均为“正确”；
    - 人工核验 result 为“通过”，且记录 2 名不同审核者。

约束
    - 只允许裁剪，不允许补条、重排或用其他骨干的候选池补缺；
    - 任一条件不满足即整体报错退出，不写出训练文件，也不把“需修改/未核验”混入数据。
"""
import csv
import io
import json
import os
import sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harp_checks import atomic_json, atomic_jsonl, atomic_text, load_records, pool_index, revision_ok

BB = ("qwen", "granite", "llama")
DIMS = ("C", "K", "D", "R", "M", "S", "U")
LEDGER_DIR = os.environ.get("LEDGER_DIR", "台账_逐对")
REVIEW_CSV = os.environ.get("REVIEW_CSV", "人工核验.csv")
POOLS = {
    "qwen": os.environ.get("CAND_POOL_QWEN", "候选池_QWEN_27410.jsonl"),
    "llama": os.environ.get("CAND_POOL_LLAMA", "候选池_LLAMA_27410.jsonl"),
    "granite": os.environ.get("CAND_POOL_GRANITE", "候选池_GRANITE_27250.jsonl"),
}
OUT_DIR = os.environ.get("FINAL_DIR", "final")
FINAL_N = int(os.environ.get("FINAL_N", "1500"))


def load_pool(path):
    groups, prompts = pool_index(load_records(path))
    raws = {(cid, idx): r.get("raw_output") for cid, rows in groups.items() for idx, r in rows.items()}
    return prompts, raws


def load_jsonl(path):
    return load_records(path)


def load_review():
    if not os.path.exists(REVIEW_CSV):
        return {}
    review = {}
    with open(REVIEW_CSV, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            pid = r["pair_id"].strip()
            if not pid or pid in review:
                raise ValueError("人工核验 pair_id 为空或重复：%r" % pid)
            review[pid] = {k: (r.get(k) or "").strip() for k in ("result", "reviewer", "note")}
    return review


def check(r, prompt, raws, rv):
    if not isinstance(prompt, str) or not prompt.strip():
        return False, "prompt 缺失"
    ok, why = revision_ok(r, text_key="revision_text", review=rv or {})
    if not ok:
        return False, why
    if type(r.get("rejected_idx")) is not int:
        return False, "拒选编号非法"
    want = raws.get((r["condition_id"], r["rejected_idx"]))
    if not isinstance(want, str) or not want.strip():
        return False, "候选池无有效拒选"
    if want != r.get("rejected_text"):
        return False, "拒选文本与候选池不一致"
    if want.strip() == r["revision_text"].strip():
        return False, "优选与拒选相同"
    return True, ""


def main():
    review = load_review()
    if not review:
        raise ValueError("人工核验 CSV 缺失或为空，停止导出：%s" % REVIEW_CSV)
    if len({Path(p).resolve() for p in POOLS.values()}) != len(BB):
        raise ValueError("三个骨干必须指定各自不同的候选池文件，不能共用同一路径")
    batches, summary = {}, {}
    # Validate all three backbones before replacing any existing output.
    for bb in BB:
        prompts, raws = load_pool(POOLS[bb])
        rows = load_jsonl(Path(LEDGER_DIR) / ("ledger_%s_1501.jsonl" % bb))[:FINAL_N]
        if len(rows) != FINAL_N:
            raise ValueError("%s：条数不足 %d；未导出" % (bb, FINAL_N))
        if len({r["pair_id"] for r in rows}) != FINAL_N or len({r["condition_id"] for r in rows}) != FINAL_N:
            raise ValueError("%s：pair_id 或 condition_id 重复；未导出" % bb)
        pairs, csv_rows, bad = [], [], Counter()
        for r in rows:
            rv = review.get(r["pair_id"])
            ok, why = check(r, prompts.get(r["condition_id"]), raws, rv)
            if not ok:
                bad[why] += 1
                continue
            rs = r.get("revision_rescore") or {}
            pairs.append({"condition_id": r["condition_id"], "source_candidate_idx": r["rejected_idx"],
                "conversations": [{"from": "human", "value": prompts[r["condition_id"]]}],
                "chosen": {"from": "gpt", "value": r["revision_text"]},
                "rejected": {"from": "gpt", "value": r["rejected_text"]},
                "reason": "condition=%s, rejected_idx=%s, H=%s" % (
                    r["condition_id"], r["rejected_idx"], (r.get("rejected_score") or {}).get("H"))})
            csv_rows.append({"pair_id": r["pair_id"], "backbone": bb, "condition_id": r["condition_id"],
                "rejected_idx": r["rejected_idx"], "H": (r.get("rejected_score") or {}).get("H"),
                "revision_rescore": json.dumps({k: rs.get(k) for k in DIMS}, ensure_ascii=False),
                "answer_ok": rs.get("answer_ok"), "analysis_ok": rs.get("analysis_ok"),
                "人工核验": rv["result"], "核验人": rv["reviewer"], "备注": rv["note"]})
        if bad or len(pairs) != FINAL_N:
            raise ValueError("%s：通过 %d / %d；%s；全部训练文件均未导出" % (bb, len(pairs), FINAL_N, dict(bad)))
        batches[bb] = (pairs, csv_rows)
        summary[bb] = {"pairs": len(pairs), "dropped": {}, "review": {"通过": len(pairs)}}
    out = Path(OUT_DIR)
    for bb, (pairs, csv_rows) in batches.items():
        atomic_jsonl(out / ("pairs_%s_1500.jsonl" % bb), pairs)
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=list(csv_rows[0]))
        writer.writeheader()
        writer.writerows(csv_rows)
        atomic_text(out / ("ledger_%s_1500.csv" % bb), "\ufeff" + stream.getvalue())
        print(bb, "->", summary[bb])
    atomic_json(out / "summary.json", summary)


if __name__ == "__main__":
    main()
