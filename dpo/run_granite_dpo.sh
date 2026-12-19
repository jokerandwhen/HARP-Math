#!/bin/bash
# Configuration paths are package-relative; model/data paths remain in YAML.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
export PATH="${HARP_TRAIN_BIN:-/path/to/venvs/harp-math/bin}:$PATH"
export CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-3}"
CFG="$HERE/granite_dpo.yaml"
MODE="${1:-run}"
if [ "$#" -gt 0 ]; then shift; fi
case "$MODE" in
  smoke)
    llamafactory-cli train "$CFG" max_steps=10 save_strategy=no eval_strategy=no do_eval=false \
      output_dir="${HARP_SMOKE_DIR:-$ROOT/smoke/granite_dpo}" "$@"
    ;;
  run)
    llamafactory-cli train "$CFG" "$@"
    ;;
  export)
    llamafactory-cli export "$ROOT/export/export_granite_dpo.yaml" "$@"
    ;;
  *) echo "usage: $0 [smoke|run|export] [LLaMA-Factory overrides]" >&2; exit 2 ;;
esac
