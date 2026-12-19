#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vLLM 批量生成：测试题生成（单温度）与 DPO 候选生成（多温度）。

与论文附录 B.1 / B.2 的对应关系：
- 测试生成：温度 0.80，最大新增 4,096 词元，每条件 1 道；
- DPO 候选：每条件 5 个，Qwen3-8B 与 Llama-3.1-8B 采用
  0.70 / 0.80 / 0.90 / 1.00 / 1.10 五档温度，Granite-3.3-8B 五个候选均为 0.70。

输入条件文件每行至少含 condition_id 与 prompt（eval120_conditions.jsonl 即此格式）。
输出每行：condition_id, candidate_idx, temperature, prompt, raw_output,
          n_tokens, finish_reason, truncated

用法：
    # 测试生成（论文 B.2）
    python gen_vllm.py --model /path/to/model --conditions eval120_conditions.jsonl \
        --out dpo1500_120.jsonl --num-candidates 1 --max-new-tokens 4096 \
        --temperature 0.80 --limit 120

    # DPO 候选（论文 B.1）
    python gen_vllm.py --model /path/to/sft --conditions pool.jsonl \
        --out cand.jsonl --num-candidates 5 --max-new-tokens 4096 \
        --temperatures 0.70,0.80,0.90,1.00,1.10

断点续跑：若 --out 已存在，按 (condition_id, candidate_idx) 跳过已生成的行。
"""
import argparse
import json
import os
import sys

TEMPLATES = {
    "qwen": "qwen",
    "llama": "llama3",
    "granite": "granite3",
    "deepseek": "deepseek",
}


def guess_template(model_path):
    p = model_path.lower()
    for key, tpl in TEMPLATES.items():
        if key in p:
            return tpl
    return None


def load_conditions(path, limit=0):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    rows.sort(key=lambda r: r["condition_id"])
    if limit:
        rows = rows[:limit]
    return rows


def done_keys(path):
    keys = set()
    if not os.path.exists(path):
        return keys
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                keys.add((r["condition_id"], r.get("candidate_idx", 0)))
    return keys


def build_inputs(tokenizer, prompts, system):
    msgs = []
    for p in prompts:
        m = []
        if system:
            m.append({"role": "system", "content": system})
        m.append({"role": "user", "content": p})
        msgs.append(m)
    try:
        return [tokenizer.apply_chat_template(
            m, tokenize=False, add_generation_prompt=True) for m in msgs]
    except Exception as exc:
        raise RuntimeError("Unable to apply the model chat template; check tokenizer/chat_template. Raw-prompt fallback is disabled.") from exc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--conditions", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--num-candidates", type=int, default=1)
    ap.add_argument("--max-new-tokens", type=int, default=4096)
    ap.add_argument("--temperature", type=float, default=0.80,
                    help="单温度生成（测试用，论文 B.2 为 0.80）")
    ap.add_argument("--temperatures", default="",
                    help="逗号分隔的多温度（DPO 候选用）；给出时覆盖 --temperature")
    ap.add_argument("--top-p", type=float, default=1.0)
    ap.add_argument("--limit", type=int, default=0, help="只生成前 N 个条件，0=全部")
    ap.add_argument("--chunk", type=int, default=200, help="每批生成的条件数")
    ap.add_argument("--tensor-parallel-size", type=int, default=1)
    ap.add_argument("--gpu-memory-utilization", type=float, default=0.90)
    ap.add_argument("--max-model-len", type=int, default=8192)
    ap.add_argument("--system", default="", help="可选的 system 提示词")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    try:
        from vllm import LLM, SamplingParams
    except ImportError:
        sys.exit("需要 vLLM：pip install vllm")

    temps = [float(x) for x in args.temperatures.split(",") if x.strip()]
    if not temps:
        temps = [args.temperature] * args.num_candidates
    elif len(temps) < args.num_candidates:
        temps = [temps[i % len(temps)] for i in range(args.num_candidates)]

    if args.num_candidates < 1 or args.chunk < 1:
        ap.error("--num-candidates and --chunk must be positive")
    if len(temps) > args.num_candidates:
        ap.error("--temperatures cannot contain more entries than --num-candidates")
    conds = load_conditions(args.conditions, args.limit)
    if len({c["condition_id"] for c in conds}) != len(conds):
        raise ValueError("Duplicate generation condition IDs")
    if any(not isinstance(c.get("prompt"), str) or not c["prompt"].strip() for c in conds):
        raise ValueError("Missing generation prompt")
    have = done_keys(args.out)
    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    print("条件 %d，已生成 %d 条" % (len(conds), len(have)), flush=True)

    llm = LLM(model=args.model,
              tensor_parallel_size=args.tensor_parallel_size,
              gpu_memory_utilization=args.gpu_memory_utilization,
              max_model_len=args.max_model_len,
              dtype="bfloat16",
              trust_remote_code=True,
              seed=args.seed)
    tokenizer = llm.get_tokenizer()
    template = guess_template(args.model)
    print("对话模板：%s" % (template or "使用 tokenizer 的 chat_template"), flush=True)

    with open(args.out, "a", encoding="utf-8") as fout:
        for start in range(0, len(conds), args.chunk):
            batch = conds[start:start + args.chunk]
            todo = []
            for c in batch:
                for i, t in enumerate(temps):
                    if (c["condition_id"], i) in have:
                        continue
                    todo.append((c["condition_id"], i, t, c["prompt"], c.get("targets")))
            if not todo:
                continue
            enc = build_inputs(tokenizer, [x[3] for x in todo], args.system)
            outs = []
            # 同一批内按温度分组，避免不同温度共用采样参数
            for t in sorted({x[2] for x in todo}):
                idxs = [k for k, x in enumerate(todo) if x[2] == t]
                sp = SamplingParams(temperature=t, top_p=args.top_p,
                                    max_tokens=args.max_new_tokens)
                res = llm.generate([enc[k] for k in idxs], sp)
                outs.extend(zip(idxs, res))
            outs.sort(key=lambda x: x[0])
            for k, res in outs:
                cid, ci, t, prompt, targets = todo[k]
                o = res.outputs[0]
                fout.write(json.dumps({
                    "condition_id": cid,
                    "candidate_idx": ci,
                    "temperature": t,
                    "prompt": prompt,
                    "targets": targets,
                    "raw_output": o.text.strip(),
                    "n_tokens": len(o.token_ids),
                    "finish_reason": o.finish_reason,
                    "truncated": o.finish_reason == "length",
                }, ensure_ascii=False) + "\n")
            fout.flush()
            print("进度 %d/%d" % (min(start + args.chunk, len(conds)), len(conds)), flush=True)

    print("完成 -> %s" % args.out)


if __name__ == "__main__":
    main()
