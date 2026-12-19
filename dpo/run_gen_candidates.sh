#!/bin/bash
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# DPO 候选生成（论文表 B1）：每条件 5 个候选
# Qwen3-8B / Llama-3.1-8B：温度 0.70、0.80、0.90、1.00、1.10
# Granite-3.3-8B：5 个候选均用 0.70
# 用法：./run_gen_candidates.sh [qwen|llama|granite]
set -euo pipefail
BB="${1:-qwen}"
DIR=/path/to/harp-math/outputs/cand_${BB}

case "$BB" in
  qwen)
    MODEL=/path/to/models/qwen3-8b-sft-mixv2
    TEMPS=0.70,0.80,0.90,1.00,1.10 ;;
  llama)
    MODEL=/path/to/models/llama-sft
    TEMPS=0.70,0.80,0.90,1.00,1.10 ;;
  granite)
    MODEL=/path/to/models/granite-sft
    TEMPS=0.70,0.70,0.70,0.70,0.70 ;;
  *)
    echo "usage: $0 [qwen|llama|granite]"; exit 1 ;;
esac

mkdir -p "$DIR"
/path/to/venvs/vllm/bin/python "${GEN_VLLM:-$ROOT/eval/gen_vllm.py}" \
  --model "$MODEL" \
  --conditions "$DIR/pool_${BB}.jsonl" \
  --out "$DIR/cand_${BB}.jsonl" \
  --num-candidates 5 --temperatures "$TEMPS" --max-new-tokens 4096 \
  > "$DIR/gen.log" 2>&1
echo "gen exit=$? lines=$(wc -l < "$DIR/cand_${BB}.jsonl" 2>/dev/null)"
