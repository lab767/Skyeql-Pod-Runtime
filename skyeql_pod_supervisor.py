"""SkyeQL Zero-SSH RunPod Community Pod Supervisor & Live Allocation Telemetry Daemon (Port 8000)."""

from __future__ import annotations

import argparse
from collections import deque
import ctypes
import datetime as dt
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from typing import Any

from plugins.coaching_core import clean_no_dashes, utc_now_iso

try:
    import psutil as _psutil  # type: ignore

    HAS_PSUTIL = True
except Exception:
    _psutil = None
    HAS_PSUTIL = False


MAX_BODY_BYTES = 262_144
TEMPLATE_VERSION = "skyeql-universal-eval-coaching-v1"

# Canonical 64+ Master Plan Environment Variables & Secret Bindings (Groups A - H)
# Note: Only boolean set/unset flags are ever returned over HTTP; secret values are NEVER exposed!
MASTER_ENV_SPEC: tuple[dict[str, Any], ...] = (
    # Group A: OpenRouter & Model Routing Governance
    {"name": "OPENROUTER_API_KEY", "group": "A", "secret": True, "default": "{{ RUNPOD_SECRET_OPENROUTER_API_KEY }}"},
    {"name": "OPENROUTER_BACKUP_API_KEY", "group": "A", "secret": True, "default": "{{ RUNPOD_SECRET_OPENROUTER_BACKUP_API_KEY }}"},
    {"name": "OPENROUTER_BASE_URL", "group": "A", "secret": False, "default": "https://openrouter.ai/api/v1"},
    {"name": "FIREWORKS_API_KEY", "group": "A", "secret": True, "default": "{{ RUNPOD_SECRET_FIREWORKS_API_KEY }}"},
    {"name": "FIREWORKS_BASE_URL", "group": "A", "secret": False, "default": "https://api.fireworks.ai/inference/v1"},
    {"name": "GEMINI_PERSONAL_API_KEY", "group": "A", "secret": True, "default": "{{ RUNPOD_SECRET_GEMINI_PERSONAL_API_KEY }}"},
    {"name": "GEMINI_PERSONAL_BASE_URL", "group": "A", "secret": False, "default": "https://generativelanguage.googleapis.com/v1beta/openai/"},
    {"name": "SKYEQL_OR_DEFAULT_PRESET", "group": "A", "secret": False, "default": "preset_coach_dpo"},
    {"name": "SKYEQL_OR_DAILY_CAP_USD", "group": "A", "secret": False, "default": "10.00"},
    {"name": "SKYEQL_OR_MAX_CONCURRENT", "group": "A", "secret": False, "default": "24"},
    {"name": "SKYEQL_OR_RPM_LIMIT", "group": "A", "secret": False, "default": "120"},
    {"name": "SKYEQL_OR_TIMEOUT_SEC", "group": "A", "secret": False, "default": "45"},
    {"name": "SKYEQL_OR_DATA_COLLECTION", "group": "A", "secret": False, "default": "deny"},
    {"name": "SKYEQL_BLOCK_FRONTIER_MODELS", "group": "A", "secret": False, "default": "1"},
    {
        "name": "SKYEQL_ALLOWED_MODEL_PREFIXES",
        "group": "A",
        "secret": False,
        "default": "google/gemma-,deepseek/,qwen/,meta-llama/,mistralai/,nvidia/",
    },
    # Group B: RunPod Control, Pod Takeover & Volume/S3 Storage
    {"name": "RUNPOD_API_KEY", "group": "B", "secret": True, "default": "{{ RUNPOD_SECRET_RUNPOD_API_KEY }}"},
    {"name": "SKYEQL_POD_ADMIN_TOKEN", "group": "B", "secret": True, "default": "{{ RUNPOD_SECRET_SKYEQL_POD_ADMIN_TOKEN }}"},
    {"name": "SKYEQL_WORKER_TOKEN", "group": "B", "secret": True, "default": "{{ RUNPOD_SECRET_SKYEQL_WORKER_TOKEN }}"},
    {"name": "RUNPOD_VOLUME_ID", "group": "B", "secret": False, "default": ""},
    {"name": "RUNPOD_S3_ACCESS_KEY", "group": "B", "secret": True, "default": "{{ RUNPOD_SECRET_RUNPOD_S3_ACCESS_KEY }}"},
    {"name": "RUNPOD_S3_SECRET_KEY", "group": "B", "secret": True, "default": "{{ RUNPOD_SECRET_RUNPOD_S3_SECRET_KEY }}"},
    {"name": "RUNPOD_S3_ENDPOINT", "group": "B", "secret": False, "default": "https://s3api-us-ne-1.runpod.io"},
    {"name": "SKYEQL_SUPERVISOR_PORT", "group": "B", "secret": False, "default": "8000"},
    {"name": "SKYEQL_WORKSPACE_DIR", "group": "B", "secret": False, "default": "/workspace/skyeql"},
    {"name": "RUNPOD_DRY_RUN", "group": "B", "secret": False, "default": "0"},
    # Group C: SkyeQL Hub & Standalone Service Mesh URLs
    {"name": "SKYEQL_PUBLIC_HUB_URL", "group": "C", "secret": False, "default": "https://skyeql-evalbuilder-production.up.railway.app"},
    {"name": "SKYEQL_EVALBUILDER_URL", "group": "C", "secret": False, "default": "https://skyeql-evalbuilder-production.up.railway.app"},
    {"name": "SKYEQL_AGI1_HUB_URL", "group": "C", "secret": False, "default": "https://skyeql-agi-1-production.up.railway.app"},
    {"name": "SKYEQL_PLACE_HUB_URL", "group": "C", "secret": False, "default": "https://skyeql-place-eval-production.up.railway.app"},
    {"name": "SKYEQL_CWPT_HUB_URL", "group": "C", "secret": False, "default": "https://cwpt-eval-hub-production.up.railway.app"},
    {"name": "SKYEQL_LIARS_HUB_URL", "group": "C", "secret": False, "default": "https://liars-holdem-eval-production.up.railway.app"},
    {
        "name": "SKYEQL_ANTWAR_HUB_URL",
        "group": "C",
        "secret": False,
        "default": "https://skyeql-evalbuilder-production.up.railway.app/api/pod_relay/antwar",
    },
    {
        "name": "SKYEQL_SPRE_HUB_URL",
        "group": "C",
        "secret": False,
        "default": "https://skyeql-evalbuilder-production.up.railway.app/api/pod_relay/spre",
    },
    # Group D: Admin Auth, Phone PWA & Cryptographic Signing
    {"name": "SKYEQL_ADMIN_TOKEN", "group": "D", "secret": True, "default": "{{ RUNPOD_SECRET_SKYEQL_ADMIN_TOKEN }}"},
    {"name": "SKYEQL_PWA_PIN", "group": "D", "secret": True, "default": "{{ RUNPOD_SECRET_SKYEQL_PWA_PIN }}"},
    {"name": "SKYEQL_HMAC_SIGNING_SECRET", "group": "D", "secret": True, "default": "{{ RUNPOD_SECRET_SKYEQL_HMAC_SIGNING_SECRET }}"},
    {"name": "SKYEQL_SEALED_HOLDOUT_SALT", "group": "D", "secret": True, "default": "{{ RUNPOD_SECRET_SKYEQL_SEALED_HOLDOUT_SALT }}"},
    # Group E: Cloud Databases, Neon Postgres, Redis & Object Storage
    {"name": "DATABASE_URL", "group": "E", "secret": True, "default": "{{ RUNPOD_SECRET_DATABASE_URL }}"},
    {"name": "DIRECT_DATABASE_URL", "group": "E", "secret": True, "default": "{{ RUNPOD_SECRET_DIRECT_DATABASE_URL }}"},
    {"name": "UPSTASH_REDIS_REST_URL", "group": "E", "secret": False, "default": ""},
    {"name": "UPSTASH_REDIS_REST_TOKEN", "group": "E", "secret": True, "default": "{{ RUNPOD_SECRET_UPSTASH_REDIS_REST_TOKEN }}"},
    {"name": "R2_ACCOUNT_ID", "group": "E", "secret": False, "default": ""},
    {"name": "R2_ACCESS_KEY_ID", "group": "E", "secret": True, "default": "{{ RUNPOD_SECRET_R2_ACCESS_KEY_ID }}"},
    {"name": "R2_SECRET_ACCESS_KEY", "group": "E", "secret": True, "default": "{{ RUNPOD_SECRET_R2_SECRET_ACCESS_KEY }}"},
    {"name": "R2_BUCKET_NAME", "group": "E", "secret": False, "default": "skyeql-traces-vault"},
    {"name": "AWS_ACCESS_KEY_ID", "group": "E", "secret": True, "default": "{{ RUNPOD_SECRET_AWS_ACCESS_KEY_ID }}"},
    {"name": "AWS_SECRET_ACCESS_KEY", "group": "E", "secret": True, "default": "{{ RUNPOD_SECRET_AWS_SECRET_ACCESS_KEY }}"},
    {"name": "AWS_DEFAULT_REGION", "group": "E", "secret": False, "default": "us-east-1"},
    # Group F: HuggingFace, W&B, GitHub Repo Sync & Local Model Servers
    {"name": "HF_TOKEN", "group": "F", "secret": True, "default": "{{ RUNPOD_SECRET_HF_TOKEN }}"},
    {"name": "HF_HOME", "group": "F", "secret": False, "default": "/workspace/hf_cache"},
    {"name": "WANDB_API_KEY", "group": "F", "secret": True, "default": "{{ RUNPOD_SECRET_WANDB_API_KEY }}"},
    {"name": "WANDB_PROJECT", "group": "F", "secret": False, "default": "skyeql-eval-arena"},
    {"name": "GITHUB_READONLY_TOKEN", "group": "F", "secret": True, "default": "{{ RUNPOD_SECRET_GITHUB_READONLY_TOKEN }}"},
    {"name": "SKYEQL_GIT_ORG", "group": "F", "secret": False, "default": "lab767"},
    {"name": "VLLM_API_BASE", "group": "F", "secret": False, "default": "http://127.0.0.1:8001/v1"},
    {"name": "VLLM_SERVED_MODEL", "group": "F", "secret": False, "default": "google/gemma-4-26b-a4b-it"},
    {"name": "VLLM_API_KEY", "group": "F", "secret": True, "default": "{{ RUNPOD_SECRET_VLLM_API_KEY }}"},
    {"name": "SGLANG_API_BASE", "group": "F", "secret": False, "default": ""},
    {"name": "SKYEQL_SERVERLESS_MODE", "group": "F", "secret": False, "default": "off"},
    {"name": "RUNPOD_SERVERLESS_ENDPOINT_ID", "group": "F", "secret": False, "default": ""},
    {"name": "RUNPOD_SERVERLESS_BASE_URL", "group": "F", "secret": False, "default": "https://api.runpod.ai/v2"},
    {"name": "RUNPOD_SERVERLESS_MAX_WORKERS", "group": "F", "secret": False, "default": "3"},
    {"name": "RUNPOD_SERVERLESS_IDLE_SEC", "group": "F", "secret": False, "default": "120"},
    {"name": "SKYEQL_AUTO_BURST_QUEUE_THRESHOLD", "group": "F", "secret": False, "default": "20"},
    {"name": "OLLAMA_HOST", "group": "F", "secret": False, "default": "http://127.0.0.1:11434"},
    # Group G: Headless Robotics, Physics, Numerics & CPU Threading
    {"name": "MUJOCO_GL", "group": "G", "secret": False, "default": "egl"},
    {"name": "PYOPENGL_PLATFORM", "group": "G", "secret": False, "default": "egl"},
    {"name": "SDL_VIDEODRIVER", "group": "G", "secret": False, "default": "dummy"},
    {"name": "MPLBACKEND", "group": "G", "secret": False, "default": "Agg"},
    {"name": "OMP_NUM_THREADS", "group": "G", "secret": False, "default": "2"},
    {"name": "MKL_NUM_THREADS", "group": "G", "secret": False, "default": "2"},
    {"name": "PYTHONUNBUFFERED", "group": "G", "secret": False, "default": "1"},
    # Group H: Anti-Leakage, Coaching Thresholds, Lifecycle & Alerts
    {"name": "SKYEQL_AUTO_RESERVE_HOLDOUT_PCT", "group": "H", "secret": False, "default": "10"},
    {"name": "SKYEQL_MIN_COACH_JEV_DELTA", "group": "H", "secret": False, "default": "12.0"},
    {"name": "SKYEQL_LEAKAGE_STRICT_MODE", "group": "H", "secret": False, "default": "1"},
    {"name": "SKYEQL_BR1_HOLD_ENABLED", "group": "H", "secret": False, "default": "1"},
    {"name": "SKYEQL_HEARTBEAT_INTERVAL_SEC", "group": "H", "secret": False, "default": "10"},
    {"name": "SKYEQL_HEARTBEAT_TIMEOUT_MIN", "group": "H", "secret": False, "default": "20"},
    {"name": "DISCORD_WEBHOOK_URL", "group": "H", "secret": True, "default": "{{ RUNPOD_SECRET_DISCORD_WEBHOOK_URL }}"},
    {"name": "SUNO_API_KEY", "group": "H", "secret": True, "default": "{{ RUNPOD_SECRET_SUNO_API_KEY }}"},
)


SERVICE_CATALOG: dict[str, dict[str, Any]] = {
    "svc_agi1_coach": {
        "repo": "Skyeql-AGI-1-Suite",
        "script": "runpod_agi1_worker.py",
        "default_args": ["--coaching"],
        "default_threads": 2,
    },
    "svc_place_coach": {
        "repo": "Skyeql-Place-Eval",
        "script": "runpod_place_worker.py",
        "default_args": ["--coaching"],
        "default_threads": 2,
    },
    "svc_antwar_arena": {
        "repo": "Skyeql-AntWar-Arena",
        "script": "runpod_antwar_worker.py",
        "default_args": ["--coaching"],
        "default_threads": 2,
    },
    "svc_spre_engine": {
        "repo": "Skyeql-SPRE-Eval",
        "script": "runpod_spre_worker.py",
        "default_args": ["--coaching"],
        "default_threads": 2,
    },
    "svc_cwpt_mcmc_llm": {
        "repo": "Skyeql-CWPT-Eval",
        "script": "runpod_eval_worker.py",
        "default_args": ["--coaching"],
        "default_threads": 2,
    },
    "svc_liars_holdem": {
        "repo": "Skyeql-LiarsHoldem-Eval",
        "script": "runpod_liars_worker.py",
        "default_args": ["--coaching"],
        "default_threads": 2,
    },
    "svc_multi_eval_blueprints": {
        "repo": "Skyeql-Pod-Runtime",
        "script": "skyeql_multi_eval_server.py",
        "default_args": ["--port", "9110"],
        "default_threads": 2,
    },
}


WORKSPACE_BUCKETS: tuple[str, ...] = (
    "coaching_pairs",
    "eval_traces",
    "agi1_dpo",
    "robotics_rollouts",
    "sealed_holdout_10pct",
    "leakage_quarantine",
    "hf_cache",
)


def _is_env_populated(var_name: str) -> bool:
    val = os.environ.get(var_name, "").strip()
    if not val or val.startswith("{{ RUNPOD_SECRET_"):
        return False
    return True


def build_env_checklist() -> dict[str, Any]:
    boolean_status: dict[str, bool] = {}
    items: list[dict[str, Any]] = []
    set_count = 0
    secrets_total = 0
    secrets_set = 0

    for spec in MASTER_ENV_SPEC:
        name = spec["name"]
        is_set = _is_env_populated(name)
        is_secret = bool(spec["secret"])
        boolean_status[name] = is_set
        if is_set:
            set_count += 1
        if is_secret:
            secrets_total += 1
            if is_set:
                secrets_set += 1
        items.append(
            {
                "name": name,
                "group": spec["group"],
                "secret": is_secret,
                "is_set": is_set,
            }
        )

    return {
        "total_count": len(MASTER_ENV_SPEC),
        "set_count": set_count,
        "unset_count": len(MASTER_ENV_SPEC) - set_count,
        "secrets_total": secrets_total,
        "secrets_set_count": secrets_set,
        "boolean_status": boolean_status,
        "items": items,
    }


def _read_system_ram_mb() -> tuple[float, float]:
    """Returns (total_mb, used_mb) via psutil, /proc/meminfo, or Win32 GlobalMemoryStatusEx."""
    if HAS_PSUTIL and _psutil is not None:
        try:
            vm = _psutil.virtual_memory()
            return round(vm.total / (1024 * 1024), 2), round((vm.total - vm.available) / (1024 * 1024), 2)
        except Exception:
            pass

    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        try:
            kv: dict[str, int] = {}
            for line in meminfo.read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split(":")
                if len(parts) == 2:
                    num = parts[1].strip().split()[0]
                    kv[parts[0].strip()] = int(num)
            total_kb = kv.get("MemTotal", 0)
            avail_kb = kv.get("MemAvailable", kv.get("MemFree", 0))
            if total_kb > 0:
                return round(total_kb / 1024.0, 2), round(max(0, total_kb - avail_kb) / 1024.0, 2)
        except Exception:
            pass

    if os.name == "nt":
        try:
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
                total_mb = stat.ullTotalPhys / (1024.0 * 1024.0)
                avail_mb = stat.ullAvailPhys / (1024.0 * 1024.0)
                return round(total_mb, 2), round(max(0.0, total_mb - avail_mb), 2)
        except Exception:
            pass

    return 16384.0, 2048.0


def _read_cpu_usage_pct() -> float:
    if HAS_PSUTIL and _psutil is not None:
        try:
            return round(float(_psutil.cpu_percent(interval=None)), 2)
        except Exception:
            pass
    loadavg = Path("/proc/loadavg")
    if loadavg.exists():
        try:
            load1 = float(loadavg.read_text(encoding="utf-8").split()[0])
            cores = max(1, os.cpu_count() or 1)
            return round(min(100.0, (load1 / cores) * 100.0), 2)
        except Exception:
            pass
    return 0.0


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    try:
        for root, _, files in os.walk(path):
            for fname in files:
                fp = os.path.join(root, fname)
                try:
                    total += os.path.getsize(fp)
                except OSError:
                    pass
    except OSError:
        pass
    return total


def _count_jsonl_lines(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for fp in path.glob("*.jsonl"):
        try:
            with open(fp, "r", encoding="utf-8") as fh:
                total += sum(1 for line in fh if line.strip())
        except OSError:
            pass
    return total


class ORQueueTracker:
    """Thread-safe pod-wide OpenRouter in-flight, queued, RPM, and daily spend tracker."""

    def __init__(self, daily_cap_usd: float = 10.0) -> None:
        self._lock = threading.Lock()
        self._today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
        self.daily_cap_usd = float(daily_cap_usd)
        self.in_flight = 0
        self.queued = 0
        self.spend_today_usd = 0.0
        self.calls_today = 0
        self._active_calls: dict[str, dict[str, Any]] = {}
        self._recent_timestamps: deque[float] = deque()
        self._recent_latencies_ms: deque[float] = deque(maxlen=200)
        self._by_service: dict[str, dict[str, Any]] = {}

    def _roll_day_unlocked(self) -> None:
        now_day = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
        if now_day != self._today:
            self._today = now_day
            self.spend_today_usd = 0.0
            self.calls_today = 0

    def _prune_rpm_unlocked(self, now_mono: float) -> None:
        cutoff = now_mono - 60.0
        while self._recent_timestamps and self._recent_timestamps[0] < cutoff:
            self._recent_timestamps.popleft()

    def record(self, payload: dict[str, Any]) -> dict[str, Any]:
        ev = str(payload.get("event", "")).strip().lower()
        call_id = str(payload.get("call_id", "")).strip()
        svc = str(payload.get("service_id", "svc_multi_eval_blueprints")).strip() or "unknown"
        now_mono = time.monotonic()

        with self._lock:
            self._roll_day_unlocked()
            self._prune_rpm_unlocked(now_mono)
            svc_entry = self._by_service.setdefault(
                svc,
                {"in_flight": 0, "queued": 0, "calls_today": 0, "spend_today_usd": 0.0},
            )

            if ev == "enqueue":
                self.queued += 1
                svc_entry["queued"] += 1
            elif ev == "dequeue":
                self.queued = max(0, self.queued - 1)
                svc_entry["queued"] = max(0, svc_entry["queued"] - 1)
            elif ev == "start":
                if call_id:
                    self._active_calls[call_id] = {
                        "service_id": svc,
                        "model": str(payload.get("model", "")),
                        "started_mono": now_mono,
                    }
                self.in_flight += 1
                svc_entry["in_flight"] += 1
                self._recent_timestamps.append(now_mono)
            elif ev == "finish":
                if call_id and call_id in self._active_calls:
                    self._active_calls.pop(call_id, None)
                self.in_flight = max(0, self.in_flight - 1)
                svc_entry["in_flight"] = max(0, svc_entry["in_flight"] - 1)
                cost = max(0.0, float(payload.get("cost_usd", 0.0) or 0.0))
                lat = max(0.0, float(payload.get("latency_ms", 0.0) or 0.0))
                self.spend_today_usd = round(self.spend_today_usd + cost, 6)
                self.calls_today += 1
                svc_entry["calls_today"] += 1
                svc_entry["spend_today_usd"] = round(svc_entry["spend_today_usd"] + cost, 6)
                if lat > 0.0:
                    self._recent_latencies_ms.append(lat)

            return self.snapshot_unlocked(now_mono)

    def snapshot_unlocked(self, now_mono: float | None = None) -> dict[str, Any]:
        ts = now_mono if now_mono is not None else time.monotonic()
        self._roll_day_unlocked()
        self._prune_rpm_unlocked(ts)
        avg_lat = (
            round(sum(self._recent_latencies_ms) / len(self._recent_latencies_ms), 2)
            if self._recent_latencies_ms
            else 0.0
        )
        return {
            "in_flight": self.in_flight,
            "queued": self.queued,
            "rpm_1m": len(self._recent_timestamps),
            "spend_today_usd": round(self.spend_today_usd, 6),
            "daily_cap_usd": round(self.daily_cap_usd, 2),
            "calls_today": self.calls_today,
            "avg_latency_ms": avg_lat,
            "by_service": {k: dict(v) for k, v in self._by_service.items()},
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self.snapshot_unlocked()


class PodSupervisorState:
    def __init__(self, workspace_dir: Path, port: int, start_heartbeat: bool = True) -> None:
        self.workspace_dir = Path(workspace_dir)
        self.port = int(port)
        self.pod_id = os.environ.get("RUNPOD_POD_ID", "").strip() or "local-dev-pod"
        self._lock = threading.RLock()

        for bucket in WORKSPACE_BUCKETS:
            if bucket == "hf_cache":
                hf_override = os.environ.get("HF_HOME", "").strip()
                target = Path(hf_override) if hf_override and not hf_override.startswith("/workspace") else (self.workspace_dir / bucket)
                if os.name != "nt" and hf_override:
                    target = Path(hf_override)
                target.mkdir(parents=True, exist_ok=True)
            else:
                (self.workspace_dir / bucket).mkdir(parents=True, exist_ok=True)

        try:
            init_cap = float(os.environ.get("SKYEQL_OR_DAILY_CAP_USD", "10.0"))
        except ValueError:
            init_cap = 10.0
        try:
            init_holdout = int(os.environ.get("SKYEQL_AUTO_RESERVE_HOLDOUT_PCT", "10"))
        except ValueError:
            init_holdout = 10

        self.claim_config: dict[str, Any] = {
            "claimed": False,
            "claimed_utc": "",
            "hub_url": os.environ.get("SKYEQL_PUBLIC_HUB_URL", "https://skyeql-evalbuilder-production.up.railway.app"),
            "direct_hub_url": "",
            "or_preset": os.environ.get("SKYEQL_OR_DEFAULT_PRESET", "preset_coach_dpo"),
            "daily_cap_usd": init_cap,
            "holdout_pct": init_holdout,
            "when_finished": "keep_warm",
        }
        self.or_tracker = ORQueueTracker(daily_cap_usd=init_cap)
        self._services: dict[str, dict[str, Any]] = {}
        self._vllm_proc: subprocess.Popen[str] | None = None
        self._vllm_meta: dict[str, Any] = {
            "model": os.environ.get("VLLM_SERVED_MODEL", "google/gemma-4-26b-a4b-it"),
            "port": 8001,
            "enable_prefix_caching": True,
            "enable_lora": True,
            "started_utc": "",
        }
        self._stop_event = threading.Event()
        self._hb_thread: threading.Thread | None = None
        if start_heartbeat:
            self._hb_thread = threading.Thread(target=self._heartbeat_loop, daemon=True, name="skyeql-pod-hb")
            self._hb_thread.start()

    def shutdown(self) -> None:
        self._stop_event.set()
        with self._lock:
            for svc_id in list(self._services.keys()):
                self._stop_service_unlocked(svc_id)
            if self._vllm_proc is not None and self._vllm_proc.poll() is None:
                try:
                    self._vllm_proc.terminate()
                except Exception:
                    pass

    def get_vllm_health(self) -> dict[str, Any]:
        port = int(self._vllm_meta.get("port", 8001))
        running = self._vllm_proc is not None and self._vllm_proc.poll() is None
        http_ready = False
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1.5) as resp:
                http_ready = resp.status < 400
        except Exception:
            http_ready = False

        vram_used_mb = 0.0
        vram_total_mb = 0.0
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                text=True,
                timeout=2.0,
                stderr=subprocess.DEVNULL,
            ).strip()
            if out:
                first = out.splitlines()[0].split(",")
                vram_used_mb = float(first[0].strip())
                vram_total_mb = float(first[1].strip())
        except Exception:
            pass

        return {
            "ok": True,
            "process_running": running,
            "http_ready": http_ready,
            "port": port,
            "model": self._vllm_meta.get("model", "google/gemma-4-26b-a4b-it"),
            "enable_prefix_caching": bool(self._vllm_meta.get("enable_prefix_caching", True)),
            "enable_lora": bool(self._vllm_meta.get("enable_lora", True)),
            "started_utc": self._vllm_meta.get("started_utc", ""),
            "vram_used_mb": vram_used_mb,
            "vram_total_mb": vram_total_mb,
        }

    def start_vllm(self, body: dict[str, Any]) -> dict[str, Any]:
        model = clean_no_dashes(str(body.get("model") or self._vllm_meta.get("model") or "google/gemma-4-26b-a4b-it").strip())
        low = model.lower()
        for banned in ("claude", "anthropic", "gpt-4", "gpt-5", "o1", "o3", "o4", "openai/"):
            if banned in low:
                raise ValueError(f"SkyeQL Firewall blocked frontier model: {model}")
        port = max(1024, min(65535, int(body.get("port", 8001))))
        max_len = max(1024, min(131072, int(body.get("max_model_len", 16384))))
        max_seqs = max(4, min(256, int(body.get("max_num_seqs", 64))))
        prefix_cache = bool(body.get("enable_prefix_caching", True))
        enable_lora = bool(body.get("enable_lora", True))
        dry_run = bool(body.get("dry_run", os.name == "nt" or os.environ.get("RUNPOD_DRY_RUN", "0") == "1"))

        cmd = [
            sys.executable,
            "-m",
            "vllm.entrypoints.openai.api_server",
            "--model",
            model,
            "--served-model-name",
            model,
            "--host",
            "0.0.0.0",
            "--port",
            str(port),
            "--gpu-memory-utilization",
            "0.92",
            "--max-model-len",
            str(max_len),
            "--max-num-seqs",
            str(max_seqs),
            "--dtype",
            "auto",
        ]
        if prefix_cache:
            cmd.append("--enable-prefix-caching")
        if enable_lora:
            cmd.extend(["--enable-lora", "--max-loras", "8", "--max-lora-rank", "64"])

        with self._lock:
            self._vllm_meta.update(
                {
                    "model": model,
                    "port": port,
                    "enable_prefix_caching": prefix_cache,
                    "enable_lora": enable_lora,
                    "started_utc": utc_now_iso(),
                }
            )
            if not dry_run:
                if self._vllm_proc is not None and self._vllm_proc.poll() is None:
                    try:
                        self._vllm_proc.terminate()
                    except Exception:
                        pass
                log_path = self.workspace_dir / "vllm_server.log"
                log_fh = open(log_path, "a", encoding="utf-8")
                self._vllm_proc = subprocess.Popen(cmd, stdout=log_fh, stderr=subprocess.STDOUT, text=True)

        return {
            "ok": True,
            "dry_run": dry_run,
            "cmd": " ".join(cmd),
            "vllm": self.get_vllm_health(),
        }

    def stop_vllm(self) -> dict[str, Any]:
        with self._lock:
            was_running = self._vllm_proc is not None and self._vllm_proc.poll() is None
            if was_running and self._vllm_proc is not None:
                try:
                    self._vllm_proc.terminate()
                    self._vllm_proc.wait(timeout=4.0)
                except Exception:
                    try:
                        self._vllm_proc.kill()
                    except Exception:
                        pass
            self._vllm_proc = None
        return {"ok": True, "stopped": was_running, "vllm": self.get_vllm_health()}

    def apply_claim(self, body: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if "hub_url" in body and str(body["hub_url"]).strip():
                self.claim_config["hub_url"] = clean_no_dashes(str(body["hub_url"]).strip())
            if "direct_hub_url" in body:
                self.claim_config["direct_hub_url"] = clean_no_dashes(str(body.get("direct_hub_url", "")).strip())
            if "or_preset" in body and str(body["or_preset"]).strip():
                self.claim_config["or_preset"] = clean_no_dashes(str(body["or_preset"]).strip())
            if "daily_cap_usd" in body:
                try:
                    cap = max(0.25, min(1000.0, float(body["daily_cap_usd"])))
                    self.claim_config["daily_cap_usd"] = round(cap, 2)
                    self.or_tracker.daily_cap_usd = round(cap, 2)
                except (TypeError, ValueError):
                    pass
            if "holdout_pct" in body:
                try:
                    self.claim_config["holdout_pct"] = max(1, min(50, int(body["holdout_pct"])))
                except (TypeError, ValueError):
                    pass
            when_fin = str(body.get("when_finished", self.claim_config["when_finished"])).strip().lower()
            if when_fin in ("keep_warm", "stop_pod", "terminate_pod"):
                self.claim_config["when_finished"] = when_fin

            self.claim_config["claimed"] = True
            self.claim_config["claimed_utc"] = utc_now_iso()

            claim_file = self.workspace_dir / "supervisor_claim.json"
            claim_file.write_text(json.dumps(self.claim_config, indent=2), encoding="utf-8")
            return dict(self.claim_config)

    def resolve_service_repo(self, repo_name: str, auto_sync_git: bool = True) -> Path:
        if repo_name == "Skyeql-Pod-Runtime":
            return Path(__file__).resolve().parent

        if os.name == "nt":
            win_path = Path(f"F:/{repo_name}")
            if win_path.exists():
                return win_path
            return self.workspace_dir / repo_name

        # Linux / RunPod Community Pod resolution under /workspace/skyeql/<Repo>
        local_win_mount = Path(f"F:/{repo_name}")
        if local_win_mount.exists():
            return local_win_mount

        target_dir = self.workspace_dir / repo_name
        if not auto_sync_git or os.environ.get("RUNPOD_DRY_RUN", "0").strip() == "1":
            return target_dir

        org = os.environ.get("SKYEQL_GIT_ORG", "lab767").strip() or "lab767"
        pat = os.environ.get("GITHUB_READONLY_TOKEN", "").strip()
        if pat and not pat.startswith("{{"):
            clone_url = f"https://x-access-token:{pat}@github.com/{org}/{repo_name}.git"
        else:
            clone_url = f"https://github.com/{org}/{repo_name}.git"

        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        if not target_dir.exists():
            subprocess.run(
                ["git", "clone", "--depth", "1", clone_url, str(target_dir)],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=90,
            )
        elif (target_dir / ".git").exists():
            subprocess.run(
                ["git", "-C", str(target_dir), "pull", "--ff-only"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=45,
            )
        return target_dir

    def _stop_service_unlocked(self, service_id: str) -> None:
        entry = self._services.pop(service_id, None)
        if not entry:
            return
        for proc in entry.get("procs", []):
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=3.0)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass

    def apply_services(self, body: dict[str, Any]) -> dict[str, Any]:
        dry_run = bool(body.get("dry_run", False)) or (os.environ.get("RUNPOD_DRY_RUN", "0").strip() == "1")
        auto_git = bool(body.get("auto_git", True))

        # Normalize flexible payload formats into a list of specs
        specs: list[dict[str, Any]] = []
        raw_services = body.get("services")
        if isinstance(raw_services, dict):
            for sid, cfg in raw_services.items():
                if isinstance(cfg, dict):
                    item = dict(cfg)
                    item["service_id"] = sid
                    specs.append(item)
                elif isinstance(cfg, bool):
                    specs.append({"service_id": sid, "action": "start" if cfg else "stop"})
        elif isinstance(raw_services, list):
            for item in raw_services:
                if isinstance(item, dict) and "service_id" in item:
                    specs.append(dict(item))
        elif "service_id" in body:
            specs.append(dict(body))

        applied: dict[str, Any] = {}
        with self._lock:
            for item in specs:
                sid = str(item.get("service_id", "")).strip()
                if sid not in SERVICE_CATALOG:
                    raise ValueError(f"Unknown service_id '{sid}'. Valid: {sorted(SERVICE_CATALOG.keys())}")

                cat = SERVICE_CATALOG[sid]
                action = str(item.get("action", "")).strip().lower()
                enabled = item.get("enabled")
                workers = int(item.get("workers", 0 if (action == "stop" or enabled is False) else 1))
                threads = max(1, min(64, int(item.get("threads", cat["default_threads"]))))

                if action == "stop" or enabled is False or workers <= 0:
                    self._stop_service_unlocked(sid)
                    applied[sid] = {"status": "stopped", "workers": 0, "threads_per_worker": threads}
                    continue

                workers = min(16, workers)
                self._stop_service_unlocked(sid)
                repo_dir = self.resolve_service_repo(cat["repo"], auto_sync_git=auto_git and not dry_run)
                script_path = repo_dir / cat["script"]
                extra_args = [str(a) for a in item.get("args", cat["default_args"])]

                child_env = os.environ.copy()
                child_env["OMP_NUM_THREADS"] = str(threads)
                child_env["MKL_NUM_THREADS"] = str(threads)
                child_env["MUJOCO_GL"] = child_env.get("MUJOCO_GL") or "egl"
                child_env["PYOPENGL_PLATFORM"] = child_env.get("PYOPENGL_PLATFORM") or "egl"
                child_env["SDL_VIDEODRIVER"] = child_env.get("SDL_VIDEODRIVER") or "dummy"
                child_env["MPLBACKEND"] = child_env.get("MPLBACKEND") or "Agg"
                child_env["PYTHONUNBUFFERED"] = "1"
                child_env["SKYEQL_WORKSPACE_DIR"] = str(self.workspace_dir)
                child_env["SKYEQL_SUPERVISOR_URL"] = f"http://127.0.0.1:{self.port}"
                child_env["SKYEQL_OR_DEFAULT_PRESET"] = str(self.claim_config["or_preset"])
                child_env["SKYEQL_AUTO_RESERVE_HOLDOUT_PCT"] = str(self.claim_config["holdout_pct"])

                procs: list[subprocess.Popen[bytes] | None] = []
                pids: list[int] = []
                logs_dir = self.workspace_dir / "eval_traces" / "service_logs"
                logs_dir.mkdir(parents=True, exist_ok=True)

                for replica in range(workers):
                    if dry_run or not script_path.exists():
                        procs.append(None)
                        pids.append(-1000 - replica)
                    else:
                        cmd = [sys.executable, str(script_path)] + extra_args
                        log_fp = open(logs_dir / f"{sid}_{replica}.log", "ab")
                        proc = subprocess.Popen(
                            cmd,
                            cwd=str(repo_dir),
                            env=child_env,
                            stdout=log_fp,
                            stderr=subprocess.STDOUT,
                        )
                        procs.append(proc)
                        pids.append(proc.pid)

                self._services[sid] = {
                    "service_id": sid,
                    "repo_dir": str(repo_dir),
                    "script": str(script_path),
                    "workers": workers,
                    "threads_per_worker": threads,
                    "allocated_threads": workers * threads,
                    "pids": pids,
                    "procs": procs,
                    "dry_run": dry_run or not script_path.exists(),
                    "started_utc": utc_now_iso(),
                    "pinned_env": {
                        "OMP_NUM_THREADS": str(threads),
                        "MKL_NUM_THREADS": str(threads),
                    },
                }
                applied[sid] = {
                    "status": "running",
                    "workers": workers,
                    "threads_per_worker": threads,
                    "allocated_threads": workers * threads,
                    "pids": pids,
                    "repo_dir": str(repo_dir),
                    "pinned_env": {"OMP_NUM_THREADS": str(threads), "MKL_NUM_THREADS": str(threads)},
                }

        return applied

    def get_allocation(self) -> dict[str, Any]:
        cores_total = max(1, os.cpu_count() or 1)
        total_ram_mb, used_ram_mb = _read_system_ram_mb()
        cpu_pct = _read_cpu_usage_pct()

        by_service_threads: dict[str, int] = {}
        by_service_ram_mb: dict[str, float] = {}
        services_view: dict[str, Any] = {}

        with self._lock:
            for sid, info in self._services.items():
                alive_count = 0
                rss_mb = 0.0
                for proc in info.get("procs", []):
                    if proc is None:
                        alive_count += 1
                    elif proc.poll() is None:
                        alive_count += 1
                        if HAS_PSUTIL and _psutil is not None:
                            try:
                                rss_mb += _psutil.Process(proc.pid).memory_info().rss / (1024.0 * 1024.0)
                            except Exception:
                                pass
                threads_alloc = alive_count * int(info["threads_per_worker"])
                by_service_threads[sid] = threads_alloc
                by_service_ram_mb[sid] = round(rss_mb, 2)
                services_view[sid] = {
                    "workers_configured": info["workers"],
                    "workers_alive": alive_count,
                    "threads_per_worker": info["threads_per_worker"],
                    "allocated_threads": threads_alloc,
                    "pids": info["pids"],
                    "dry_run": info["dry_run"],
                    "pinned_env": info["pinned_env"],
                    "started_utc": info["started_utc"],
                }

        threads_allocated = sum(by_service_threads.values())
        disk = shutil.disk_usage(self.workspace_dir)

        ws_breakdown: dict[str, Any] = {"root_path": str(self.workspace_dir)}
        for bucket in WORKSPACE_BUCKETS:
            if bucket == "hf_cache":
                hf_env = os.environ.get("HF_HOME", "").strip()
                hf_dir = Path(hf_env) if (hf_env and os.name != "nt") else (self.workspace_dir / "hf_cache")
                ws_breakdown[bucket] = _dir_size_bytes(hf_dir)
            else:
                ws_breakdown[bucket] = _dir_size_bytes(self.workspace_dir / bucket)
        ws_breakdown["free_bytes"] = int(disk.free)
        ws_breakdown["total_bytes"] = int(disk.total)

        coaching_count = _count_jsonl_lines(self.workspace_dir / "coaching_pairs")
        sealed_count = _count_jsonl_lines(self.workspace_dir / "sealed_holdout_10pct")
        quarantine_count = _count_jsonl_lines(self.workspace_dir / "leakage_quarantine")

        return {
            "ok": True,
            "pod_id": self.pod_id,
            "updated_utc": utc_now_iso(),
            "cpu": {
                "cores_total": cores_total,
                "threads_allocated": threads_allocated,
                "headroom_cores": max(0, cores_total - threads_allocated),
                "usage_pct": cpu_pct,
                "by_service": by_service_threads,
            },
            "ram": {
                "total_mb": total_ram_mb,
                "used_mb": used_ram_mb,
                "free_mb": round(max(0.0, total_ram_mb - used_ram_mb), 2),
                "usage_pct": round((used_ram_mb / max(1.0, total_ram_mb)) * 100.0, 2),
                "by_service_mb": by_service_ram_mb,
            },
            "workspace": ws_breakdown,
            "counts": {
                "coaching_pairs_verified": coaching_count,
                "sealed_holdout_pairs": sealed_count,
                "leakage_quarantined": quarantine_count,
            },
            "or_queue": self.or_tracker.snapshot(),
            "services": services_view,
        }

    def build_compact_heartbeat(self) -> dict[str, Any]:
        alloc = self.get_allocation()
        or_q = alloc["or_queue"]
        payload = {
            "pod_id": self.pod_id,
            "template_version": TEMPLATE_VERSION,
            "updated_utc": alloc["updated_utc"],
            "or_preset": self.claim_config["or_preset"],
            "when_finished": self.claim_config["when_finished"],
            "cpu": {
                "cores_total": alloc["cpu"]["cores_total"],
                "threads_allocated": alloc["cpu"]["threads_allocated"],
                "usage_pct": alloc["cpu"]["usage_pct"],
            },
            "ram": {
                "total_mb": alloc["ram"]["total_mb"],
                "used_mb": alloc["ram"]["used_mb"],
            },
            "workspace": {
                k: alloc["workspace"][k]
                for k in (
                    "coaching_pairs",
                    "eval_traces",
                    "agi1_dpo",
                    "robotics_rollouts",
                    "sealed_holdout_10pct",
                    "leakage_quarantine",
                    "hf_cache",
                    "free_bytes",
                )
            },
            "counts": alloc["counts"],
            "or_queue": {
                "in_flight": or_q["in_flight"],
                "queued": or_q["queued"],
                "rpm_1m": or_q["rpm_1m"],
                "spend_today_usd": or_q["spend_today_usd"],
            },
            "active_services": list(alloc["services"].keys()),
        }
        return payload

    def push_heartbeat_once(self) -> bool:
        hb = self.build_compact_heartbeat()
        raw = json.dumps(hb, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        if len(raw) >= 4096:
            hb["active_services"] = hb["active_services"][:8]
            raw = json.dumps(hb, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

        headers = {"Content-Type": "application/json"}
        worker_tok = os.environ.get("SKYEQL_WORKER_TOKEN", "").strip()
        if worker_tok and not worker_tok.startswith("{{"):
            headers["Authorization"] = f"Bearer {worker_tok}"

        ok_any = False
        hub_url = str(self.claim_config.get("hub_url", "")).strip()
        if hub_url:
            req = urllib.request.Request(
                hub_url.rstrip("/") + "/api/pod_relay/heartbeat",
                data=raw,
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=4.0):
                    ok_any = True
            except Exception:
                pass

        direct_url = str(self.claim_config.get("direct_hub_url", "")).strip()
        if direct_url:
            req2 = urllib.request.Request(
                direct_url.rstrip("/") + "/api/pods/heartbeat",
                data=raw,
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(req2, timeout=4.0):
                    ok_any = True
            except Exception:
                pass

        return ok_any

    def _heartbeat_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                interval = float(os.environ.get("SKYEQL_HEARTBEAT_INTERVAL_SEC", "10"))
            except ValueError:
                interval = 10.0
            interval = max(2.0, min(120.0, interval))
            if self._stop_event.wait(interval):
                break
            try:
                self.push_heartbeat_once()
            except Exception:
                pass


class PodSupervisorHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(
        self,
        addr: tuple[str, int],
        workspace_dir: Path,
        start_heartbeat: bool = True,
    ) -> None:
        super().__init__(addr, PodSupervisorHandler)
        actual_port = self.server_address[1]
        self.state = PodSupervisorState(
            workspace_dir=workspace_dir,
            port=actual_port,
            start_heartbeat=start_heartbeat,
        )

    def server_close(self) -> None:
        self.state.shutdown()
        super().server_close()


class PodSupervisorHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _check_bearer_auth(self, require_explicit_token: bool = False) -> bool:
        expected = os.environ.get("SKYEQL_POD_ADMIN_TOKEN", "").strip()
        if expected.startswith("{{"):
            expected = ""
        owner_tok = os.environ.get("SKYEQL_ADMIN_TOKEN", "").strip()
        if owner_tok.startswith("{{"):
            owner_tok = ""

        valid_tokens = [t for t in (expected, owner_tok) if t]
        if not expected and not require_explicit_token:
            return True
        if not valid_tokens:
            return False

        auth_hdr = (self.headers.get("Authorization") or "").strip()
        if not auth_hdr.startswith("Bearer "):
            return False
        provided = auth_hdr[len("Bearer ") :].strip()
        return provided in valid_tokens

    def _send_json(self, status: int, payload: Any) -> None:
        raw = clean_no_dashes(json.dumps(payload, ensure_ascii=False)).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length"})
            return None
        if length < 0 or length > MAX_BODY_BYTES:
            self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Payload out of bounds"})
            return None
        if length == 0:
            return {}
        try:
            parsed = json.loads(self.rfile.read(length).decode("utf-8", errors="replace"))
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Malformed JSON body"})
            return None

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        srv: PodSupervisorHTTPServer = self.server  # type: ignore[assignment]

        if not self._check_bearer_auth():
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Missing or invalid Bearer SKYEQL_POD_ADMIN_TOKEN"})
            return

        if path == "/api/supervisor/health":
            checklist = build_env_checklist()
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "ready": True,
                    "service": "skyeql_pod_supervisor",
                    "template_version": TEMPLATE_VERSION,
                    "pod_id": srv.state.pod_id,
                    "claimed": bool(srv.state.claim_config["claimed"]),
                    "claim_config": dict(srv.state.claim_config),
                    "psutil_enabled": HAS_PSUTIL,
                    "env_checklist": checklist,
                },
            )
            return

        if path == "/api/supervisor/allocation":
            self._send_json(HTTPStatus.OK, srv.state.get_allocation())
            return

        if path == "/api/supervisor/vllm/health":
            self._send_json(HTTPStatus.OK, srv.state.get_vllm_health())
            return

        if path == "/api/supervisor/export_bundle":
            qs = urllib.parse.parse_qs(parsed.query)
            include_sealed = (qs.get("include_sealed") or ["0"])[0] == "1"
            if include_sealed and not self._check_bearer_auth(require_explicit_token=True):
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"error": "Unlocking sealed_holdout_10pct requires an explicit valid admin Bearer token"},
                )
                return

            lines: list[str] = []
            folders = [srv.state.workspace_dir / "coaching_pairs"]
            if include_sealed:
                folders.append(srv.state.workspace_dir / "sealed_holdout_10pct")

            for folder in folders:
                if folder.exists():
                    for fp in sorted(folder.glob("*.jsonl")):
                        try:
                            for raw_line in fp.read_text(encoding="utf-8").splitlines():
                                stripped = raw_line.strip()
                                if stripped:
                                    lines.append(clean_no_dashes(stripped))
                        except OSError:
                            pass

            payload_bytes = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Content-Length", str(len(payload_bytes)))
            self.send_header("Content-Disposition", f'attachment; filename="{srv.state.pod_id}_coaching_bundle.jsonl"')
            self.end_headers()
            self.wfile.write(payload_bytes)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown supervisor GET route"})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        srv: PodSupervisorHTTPServer = self.server  # type: ignore[assignment]

        if not self._check_bearer_auth():
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Missing or invalid Bearer SKYEQL_POD_ADMIN_TOKEN"})
            return

        body = self._read_json()
        if body is None:
            return

        if path == "/api/supervisor/claim":
            claim = srv.state.apply_claim(body)
            self._send_json(HTTPStatus.OK, {"ok": True, "pod_id": srv.state.pod_id, "claim": claim})
            return

        if path == "/api/supervisor/services/apply":
            try:
                applied = srv.state.apply_services(body)
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, {"ok": True, "pod_id": srv.state.pod_id, "applied": applied})
            return

        if path == "/api/supervisor/or_track":
            snap = srv.state.or_tracker.record(body)
            self._send_json(HTTPStatus.OK, {"ok": True, "or_queue": snap})
            return

        if path == "/api/supervisor/vllm/start":
            try:
                started = srv.state.start_vllm(body)
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, started)
            return

        if path == "/api/supervisor/vllm/stop":
            self._send_json(HTTPStatus.OK, srv.state.stop_vllm())
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown supervisor POST route"})


def main() -> None:
    parser = argparse.ArgumentParser(description="SkyeQL Zero-SSH RunPod Community Pod Supervisor")
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("SKYEQL_SUPERVISOR_PORT", "8000")),
    )
    parser.add_argument(
        "--workspace",
        type=str,
        default=os.environ.get(
            "SKYEQL_WORKSPACE_DIR",
            "/workspace/skyeql" if os.name != "nt" else "./workspace_skyeql",
        ),
    )
    args = parser.parse_args()
    srv = PodSupervisorHTTPServer(("0.0.0.0", args.port), Path(args.workspace), start_heartbeat=True)
    print(
        f"skyeql_pod_supervisor listening on http://0.0.0.0:{args.port} (pod_id={srv.state.pod_id}, workspace={args.workspace})",
        flush=True,
    )
    srv.serve_forever()


if __name__ == "__main__":
    main()
