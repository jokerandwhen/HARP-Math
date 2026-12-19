#!/bin/bash
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
set -euo pipefail
# DPO 模型的评测生成（120 组条件，最大新增 4,096 词元）
OUT_DIR="${OUT_DIR:-/path/to/harp-math/outputs/baselines}"
mkdir -p "$OUT_DIR"
cd "$OUT_DIR"
CUDA_VISIBLE_DEVICES=6,7 /path/to/venvs/vllm/bin/python "${GEN_VLLM:-$ROOT/eval/gen_vllm.py}" \
  --model /path/to/models/qwen3-8b-sft-dpo-1500 \
  --conditions "${EVAL_SET:-$ROOT/eval/eval120_conditions.jsonl}" --out dpo1500_120.jsonl \
  --num-candidates 1 --max-new-tokens 4096 --temperature 0.80 --limit 120 > gen_dpo1500.log 2>&1
echo "gen exit=$? lines=$(wc -l < dpo1500_120.jsonl 2>/dev/null)"
