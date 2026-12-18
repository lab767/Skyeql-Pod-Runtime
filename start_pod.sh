#!/usr/bin/env bash
set -euo pipefail

export SKYEQL_WORKSPACE_DIR="${SKYEQL_WORKSPACE_DIR:-/workspace/skyeql}"
export HF_HOME="${HF_HOME:-/workspace/hf_cache}"
export SKYEQL_SUPERVISOR_PORT="${SKYEQL_SUPERVISOR_PORT:-8000}"
export MUJOCO_GL="${MUJOCO_GL:-egl}"
export PYOPENGL_PLATFORM="${PYOPENGL_PLATFORM:-egl}"
export SDL_VIDEODRIVER="${SDL_VIDEODRIVER:-dummy}"
export MPLBACKEND="${MPLBACKEND:-Agg}"
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-2}"
export MKL_NUM_THREADS="${MKL_NUM_THREADS:-2}"
export PYTHONUNBUFFERED=1

mkdir -p \
  "${SKYEQL_WORKSPACE_DIR}/coaching_pairs" \
  "${SKYEQL_WORKSPACE_DIR}/eval_traces" \
  "${SKYEQL_WORKSPACE_DIR}/agi1_dpo" \
  "${SKYEQL_WORKSPACE_DIR}/robotics_rollouts" \
  "${SKYEQL_WORKSPACE_DIR}/sealed_holdout_10pct" \
  "${SKYEQL_WORKSPACE_DIR}/leakage_quarantine" \
  "${HF_HOME}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "${SCRIPT_DIR}/skyeql_pod_supervisor.py" \
  --port "${SKYEQL_SUPERVISOR_PORT}" \
  --workspace "${SKYEQL_WORKSPACE_DIR}"
