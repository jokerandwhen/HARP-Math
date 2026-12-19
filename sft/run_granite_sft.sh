#!/bin/bash
# Configuration paths are package-relative; model/data paths remain in YAML.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
export PATH="${HARP_TRAIN_BIN:-/path/to/venvs/harp-math/bin}:$PATH"
export CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-6,7}"
export FORCE_TORCHRUN="${FORCE_TORCHRUN:-1}"
export NPROC_PER_NODE="${NPROC_PER_NODE:-2}"
CFG="$HERE/granite_sft.yaml"
MODE="${1:-run}"
if [ "$#" -gt 0 ]; then shift; fi
case "$MODE" in
  smoke)
    llamafactory-cli train "$CFG" max_steps=10 save_strategy=no eval_strategy=no do_eval=false \
      output_dir="${HARP_SMOKE_DIR:-$ROOT/smoke/granite_sft}" "$@"
    ;;
  run)
    llamafactory-cli train "$CFG" "$@"
    llamafactory-cli export "$ROOT/export/export_granite_sft.yaml"
    ;;
  export)
    llamafactory-cli export "$ROOT/export/export_granite_sft.yaml" "$@"
    ;;
  *) echo "usage: $0 [smoke|run|export] [LLaMA-Factory overrides]" >&2; exit 2 ;;
esac
