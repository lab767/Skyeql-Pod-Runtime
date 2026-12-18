# Skyeql-Pod-Runtime

Zero-SSH RunPod Community Pod Takeover Supervisor (`skyeql_pod_supervisor.py`) and Unified Multi-Eval Blueprint & Coaching Daemon (`skyeql_multi_eval_server.py`).

## Core Components

1. **`skyeql_pod_supervisor.py` (Port `8000`):**
   - Pure Python stdlib `ThreadingHTTPServer` so any Community Pod boots in seconds with zero external web-framework dependencies (optional `psutil` with `/proc` and `shutil.disk_usage` stdlib fallbacks).
   - Bearer token guard via `SKYEQL_POD_ADMIN_TOKEN`.
   - `GET /api/supervisor/health`: Readiness, `pod_id` (`RUNPOD_POD_ID`), and boolean-only set/unset checklist across all Master Plan environment variables and `RUNPOD_SECRET_*` bindings (never leaks secret values).
   - `POST /api/supervisor/claim`: Binds `hub_url`, `or_preset`, `daily_cap_usd`, `holdout_pct` (`10`), and `when_finished` (`keep_warm` | `stop_pod`).
   - `POST /api/supervisor/services/apply`: Starts, stops, or scales worker subprocesses (`svc_agi1_coach`, `svc_place_coach`, `svc_antwar_arena`, `svc_spre_engine`, `svc_cwpt_mcmc_llm`, `svc_liars_holdem`, `svc_multi_eval_blueprints`), pinning `OMP_NUM_THREADS` / `MKL_NUM_THREADS` and auto-cloning `lab767/<Repo>` on Linux `/workspace/skyeql` or binding `F:\<Repo>` locally on Windows.
   - `GET /api/supervisor/allocation`: Live CPU core/thread allocation, RAM total/used MB, `/workspace` Goodsoup-style bucket sizes, coaching pair counts, and `or_queue` (`in_flight`, `queued`, `rpm_1m`, `spend_today_usd`).
   - `POST /api/supervisor/or_track`: Internal endpoint tracking `start` and `finish` of OpenRouter calls across child workers.
   - `GET /api/supervisor/export_bundle`: Streams JSONL verified coaching pairs while keeping `sealed_holdout_10pct` quarantined unless `?include_sealed=1` is accompanied by an explicit admin Bearer token.
   - Background 10-second compact (`< 4 KB`) heartbeat thread posting to `${SKYEQL_PUBLIC_HUB_URL}/api/pod_relay/heartbeat`.

2. **`skyeql_multi_eval_server.py` (Port `9110`) + `plugins/`:**
   - `coaching_core.py`: Standardized 3-turn **Blind Student -> Deterministic Verifier Diagnostic (zero answer leak) -> Gemma-4 Coach Critique (`<= 180` tokens) -> Student `W=0` Retry** loop with SHA-256 passporting and `SHA256(seed_id + salt) % 100 < 10` routing into `sealed_holdout_10pct/` vs `coaching_pairs/`.
   - `mocha_physics.py`: Vessel displacement clipping + enthalpy mixing + Newton cooling inversion.
   - `vision_rail.py`: DMA row-stride padding and vector reallocation dangling-pointer localization.
   - `saif_fim_dsr.py`: Gradient energy vs holdout descent alignment anchor retention classifier.
   - `telephone_10hop.py`: SHA-256 pointer envelope vs 10-hop lossy retelling drift audit.
   - `edgecalc_fp64.py`: High-precision `Decimal`/`mpmath` oracle vs IEEE-754 `float64` catastrophic cancellation and sub-ULP summation.
   - `robotics_suite.py`: Covers 5 embodied robotics failure domains (wet-glass slip margin, quadruped contact latency, VLA Snell refraction + extrinsic drift + action-chunk lag, mirror-corridor symmetry breaking, bimanual capstan cable closure) and computes all 25 orthogonal robotics telemetry metrics.

## Hard Invariants

- **Non-Frontier Open-Weight Only + Zero Data Collection:** Allows `google/gemma-*`, `deepseek/*`, `qwen/*`, `meta-llama/*`, `mistralai/*`, `nvidia/*`; blocks `claude*`, `gpt-*`, `o1*`, `o3*`, `o4*`, `openai/*`, `anthropic/*`; sets `"provider": {"data_collection": "deny"}` on 100% of OpenRouter requests.
- **Zero Prompt Leakage:** Pre-flight regex and secret-marker audit blocks internal benchmark names, governing formulas, and answers.
- **Strict ASCII Typography:** Zero Unicode em dashes or en dashes anywhere in code, prompts, or outputs.

## Running Tests

```bash
python -m unittest discover -s tests -v
```
