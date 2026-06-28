#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

# RTX 5070 only — hide AMD iGPU from CUDA/Ollama client libs.
export CUDA_VISIBLE_DEVICES="${CUDA_DEVICE_ID:-0}"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
export OLLAMA_GPU=1
export OLLAMA_NUM_GPU=999
export OLLAMA_MAX_LOADED_MODELS=1
export OLLAMA_NUM_PARALLEL=1

# Cap CPU thread pools used by numeric libs (Ryzen thermal headroom).
CPU_PCT="${CPU_LIMIT_PCT:-70}"
TOTAL="$(nproc)"
WORKERS="$(python3 - <<PY
import math, os
total = int("${TOTAL}")
pct = float("${CPU_PCT}")
print(max(1, int(total * pct / 100)))
PY
)"
export CPU_LIMIT_PCT="${CPU_PCT}"
export OMP_NUM_THREADS="${WORKERS}"
export MKL_NUM_THREADS="${WORKERS}"
export OPENBLAS_NUM_THREADS="${WORKERS}"
export NUMEXPR_NUM_THREADS="${WORKERS}"

# Soft affinity: first N logical CPUs only (best-effort).
if command -v taskset >/dev/null 2>&1; then
  MASK="$(python3 - <<PY
workers = int("${WORKERS}")
print(",".join(str(i) for i in range(workers)))
PY
)"
  exec taskset -c "${MASK}" .venv/bin/python -m bot.main
fi

exec .venv/bin/python -m bot.main
