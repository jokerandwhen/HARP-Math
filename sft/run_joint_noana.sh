#!/bin/bash
# 对照组 Joint-noana 的 SFT 启动脚本（论文 5.1，训练 782 步）
set -euo pipefail
export PATH=/path/to/venvs/harp-math/bin:$PATH
export CUDA_VISIBLE_DEVICES=6,7
export FORCE_TORCHRUN=1
export NPROC_PER_NODE=2

CFG="$(cd "$(dirname "$0")" && pwd)/joint_noana.yaml"
DIR=/path/to/harp-math/outputs/ablations/joint_noana
LOG=$DIR/train.log

mkdir -p "$DIR/logs"

case "${1:-run}" in
  smoke)
    echo "[smoke] 20 steps"
    timeout 900 llamafactory-cli train "$CFG" \
      max_steps=20 save_strategy=no eval_strategy=no do_eval=false \
      output_dir=$DIR/smoke > "$DIR/smoke.log" 2>&1
    echo "[smoke] exit=$?"
    tail -5 "$DIR/smoke.log"
    ;;
  run)
    nohup llamafactory-cli train "$CFG" > "$LOG" 2>&1 &
    echo "[run] pid=$!"
    ;;
  *)
    echo "usage: $0 [smoke|run]"
    ;;
esac
