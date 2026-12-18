"""Standardized 3-Turn Blind Student -> Verifier Diagnostic -> Gemma-4 Coach -> W=0 Retry Engine."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable


ALLOWED_DEFAULT_PREFIXES: tuple[str, ...] = (
    "google/gemma-",
    "deepseek/",
    "qwen/",
    "meta-llama/",
    "mistralai/",
    "nvidia/",
)

BLOCKED_FRONTIER_PREFIXES: tuple[str, ...] = (
    "claude",
    "gpt-",
    "o1",
    "o3",
    "o4",
    "openai/",
    "anthropic/",
)

BANNED_PROMPT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("starbucks", re.compile(r"\bstarbucks\b", re.IGNORECASE)),
    ("vision_rail", re.compile(r"\bvision[-_\s]?rail\b", re.IGNORECASE)),
    ("saif", re.compile(r"\bsaif\b", re.IGNORECASE)),
    ("edgecalc", re.compile(r"\bedgecalc\b", re.IGNORECASE)),
    ("spre", re.compile(r"\bspre\b", re.IGNORECASE)),
    ("skyeql", re.compile(r"\bskyeql\b", re.IGNORECASE)),
    ("websports", re.compile(r"\bwebsports\b", re.IGNORECASE)),
    ("freako", re.compile(r"\bfreako\b", re.IGNORECASE)),
    ("cwpt", re.compile(r"\bcwpt\b", re.IGNORECASE)),
    ("agi_1", re.compile(r"\bagi[-_\s]?1(?:\.[123])?\b", re.IGNORECASE)),
    ("jev_threshold", re.compile(r"\bjev[_\s-]*threshold\b", re.IGNORECASE)),
    ("pass_threshold", re.compile(r"\bpass[_\s-]*threshold\b", re.IGNORECASE)),
)


class FrontierModelBlockedError(ValueError):
    """Raised when a frontier or unapproved model identifier is requested."""


class PromptLeakageError(ValueError):
    """Raised when a candidate-facing prompt or diagnostic leaks internal benchmark terms or answers."""


def clean_no_dashes(text: str) -> str:
    if not text:
        return ""
    return str(text).replace("\u2014", "-").replace("\u2013", "-")


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_non_frontier_model(model_id: str) -> str:
    cleaned = clean_no_dashes(str(model_id or "").strip())
    if not cleaned:
        raise FrontierModelBlockedError("Model identifier cannot be empty")

    lower = cleaned.lower()
    tail = lower.split("/", 1)[-1]
    block_enabled = os.environ.get("SKYEQL_BLOCK_FRONTIER_MODELS", "1").strip() != "0"

    if block_enabled:
        for bad in BLOCKED_FRONTIER_PREFIXES:
            if lower.startswith(bad) or tail.startswith(bad) or f"/{bad}" in lower:
                raise FrontierModelBlockedError(f"Blocked frontier model family: {cleaned}")

        raw_allowed = os.environ.get("SKYEQL_ALLOWED_MODEL_PREFIXES", "").strip()
        if raw_allowed:
            allowed_prefixes = tuple(p.strip().lower() for p in raw_allowed.split(",") if p.strip())
        else:
            allowed_prefixes = ALLOWED_DEFAULT_PREFIXES

        if not any(lower.startswith(prefix) for prefix in allowed_prefixes):
            raise FrontierModelBlockedError(
                f"Model '{cleaned}' is outside allowed open-weight prefixes: {', '.join(allowed_prefixes)}"
            )

    return cleaned


def build_openrouter_payload(
    model: str,
    messages: list[dict[str, str]],
    max_tokens: int = 1536,
    temperature: float = 0.2,
    reasoning_tokens: int = 0,
) -> dict[str, Any]:
    checked_model = validate_non_frontier_model(model)
    sanitized_messages = [
        {
            "role": clean_no_dashes(str(m.get("role", "user"))),
            "content": clean_no_dashes(str(m.get("content", ""))),
        }
        for m in messages
    ]
    payload: dict[str, Any] = {
        "model": checked_model,
        "messages": sanitized_messages,
        "max_tokens": max(32, int(max_tokens)),
        "temperature": float(temperature),
        "provider": {"data_collection": "deny"},
    }
    if int(reasoning_tokens) > 0:
        payload["reasoning"] = {"max_tokens": int(reasoning_tokens)}
    return payload


def audit_prompt_leakage(
    prompt_text: str,
    forbidden_literals: list[str] | None = None,
) -> dict[str, Any]:
    cleaned = clean_no_dashes(prompt_text)
    violations: list[str] = []
    for label, pattern in BANNED_PROMPT_PATTERNS:
        if pattern.search(cleaned):
            violations.append(f"banned_term:{label}")
    if "\u2014" in prompt_text or "\u2013" in prompt_text:
        violations.append("unicode_dash_detected")
    for lit in forbidden_literals or []:
        lit_s = str(lit).strip()
        if len(lit_s) >= 4 and lit_s.lower() in cleaned.lower():
            violations.append(f"forbidden_literal:{lit_s[:24]}")
    return {"clean": len(violations) == 0, "violations": violations}


def audit_diagnostic_leakage(diagnostic_text: str, secret_markers: list[str]) -> dict[str, Any]:
    cleaned = clean_no_dashes(diagnostic_text)
    violations: list[str] = []
    for marker in secret_markers:
        token = str(marker).strip()
        if len(token) >= 3 and token.lower() in cleaned.lower():
            violations.append(f"answer_leak:{token[:24]}")
    base = audit_prompt_leakage(cleaned)
    violations.extend(base["violations"])
    return {"clean": len(violations) == 0, "violations": violations}


def truncate_to_token_cap(text: str, max_tokens: int = 180) -> str:
    cleaned = clean_no_dashes(text).strip()
    words = cleaned.split()
    # Conservative 1 word ~= 1.3 tokens cap so output never exceeds 180 tokens
    max_words = max(16, int(max_tokens * 0.75))
    if len(words) <= max_words:
        return cleaned
    return " ".join(words[:max_words]).rstrip(".,;:") + "."


def is_sealed_holdout(
    seed_id: str,
    salt: str | None = None,
    holdout_pct: int | None = None,
) -> bool:
    actual_salt = salt if salt is not None else os.environ.get("SKYEQL_SEALED_HOLDOUT_SALT", "skyeql-default-salt")
    if holdout_pct is None:
        try:
            pct = int(os.environ.get("SKYEQL_AUTO_RESERVE_HOLDOUT_PCT", "10"))
        except ValueError:
            pct = 10
    else:
        pct = int(holdout_pct)
    pct = max(0, min(100, pct))
    digest = hashlib.sha256(f"{seed_id}{actual_salt}".encode("utf-8")).hexdigest()
    bucket = int(digest, 16) % 100
    return bucket < pct


def compute_trace_passport(record: dict[str, Any], signing_secret: str | None = None) -> dict[str, str]:
    canonical = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    sha256_hex = hashlib.sha256(canonical).hexdigest()
    secret = signing_secret if signing_secret is not None else os.environ.get("SKYEQL_HMAC_SIGNING_SECRET", "")
    hmac_hex = ""
    if secret:
        hmac_hex = hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    return {
        "schema": "skyeql-coaching-passport-v1",
        "sha256": sha256_hex,
        "hmac_sha256": hmac_hex,
    }


def extract_json_object(raw_text: str) -> dict[str, Any]:
    text = str(raw_text or "").strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        try:
            parsed = json.loads(fenced.group(1))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        snippet = text[start : end + 1]
        try:
            parsed = json.loads(snippet)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return {}


class OpenRouterCoachClient:
    """Non-frontier OpenRouter HTTP client with pod supervisor call-tracking hooks."""

    def __init__(
        self,
        or_track_hook: Callable[[dict[str, Any]], None] | None = None,
        supervisor_url: str | None = None,
    ) -> None:
        self.or_track_hook = or_track_hook
        self.supervisor_url = (
            supervisor_url
            if supervisor_url is not None
            else os.environ.get("SKYEQL_SUPERVISOR_URL", "").strip()
        )
        self._lock = threading.Lock()
        self._spent_usd = 0.0

    def _emit_track(self, event_payload: dict[str, Any]) -> None:
        if self.or_track_hook is not None:
            try:
                self.or_track_hook(event_payload)
            except Exception:
                pass
        if self.supervisor_url:
            url = self.supervisor_url.rstrip("/") + "/api/supervisor/or_track"
            headers = {"Content-Type": "application/json"}
            token = os.environ.get("SKYEQL_POD_ADMIN_TOKEN", "").strip()
            if token:
                headers["Authorization"] = f"Bearer {token}"
            req = urllib.request.Request(
                url,
                data=json.dumps(event_payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=2.0):
                    pass
            except Exception:
                pass

    def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        max_tokens: int = 1536,
        temperature: float = 0.2,
        reasoning_tokens: int = 0,
        service_id: str = "svc_multi_eval_blueprints",
        eval_id: str = "unknown",
    ) -> dict[str, Any]:
        payload = build_openrouter_payload(
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            reasoning_tokens=reasoning_tokens,
        )
        primary_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
        backup_key = os.environ.get("OPENROUTER_BACKUP_API_KEY", "").strip()
        keys = [k for k in (primary_key, backup_key) if k]
        if not keys:
            raise RuntimeError("OPENROUTER_API_KEY is not set for live coaching mode")

        try:
            daily_cap = float(os.environ.get("SKYEQL_OR_DAILY_CAP_USD", "10.0"))
        except ValueError:
            daily_cap = 10.0
        with self._lock:
            if self._spent_usd >= daily_cap:
                raise RuntimeError(f"Daily OpenRouter spend cap reached (${self._spent_usd:.4f} >= ${daily_cap:.2f})")

        base_url = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
        try:
            timeout_sec = float(os.environ.get("SKYEQL_OR_TIMEOUT_SEC", "45"))
        except ValueError:
            timeout_sec = 45.0

        call_id = f"or_{uuid.uuid4().hex[:12]}"
        t0 = time.perf_counter()
        self._emit_track(
            {
                "event": "start",
                "call_id": call_id,
                "service_id": service_id,
                "eval_id": eval_id,
                "model": payload["model"],
            }
        )

        last_err: Exception | None = None
        raw_resp: dict[str, Any] = {}
        try:
            for key in keys:
                req = urllib.request.Request(
                    f"{base_url}/chat/completions",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {key}",
                        "HTTP-Referer": "https://skyeql-evalbuilder-production.up.railway.app",
                        "X-Title": "SkyeQL Pod Coaching Runtime",
                    },
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                        raw_resp = json.loads(resp.read().decode("utf-8", errors="replace"))
                        last_err = None
                        break
                except urllib.error.HTTPError as exc:
                    last_err = exc
                    if exc.code not in (402, 429, 500, 502, 503, 504):
                        break
                except Exception as exc:
                    last_err = exc

            if last_err is not None:
                raise RuntimeError(f"OpenRouter request failed: {last_err}")

            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            choices = raw_resp.get("choices") or [{}]
            msg = choices[0].get("message") or {}
            content = clean_no_dashes(str(msg.get("content") or ""))
            usage = raw_resp.get("usage") or {}
            total_tokens = int(usage.get("total_tokens") or 0)
            cost_usd = float(usage.get("cost") or (total_tokens * 0.00000025))
            with self._lock:
                self._spent_usd += max(0.0, cost_usd)
            self._emit_track(
                {
                    "event": "finish",
                    "call_id": call_id,
                    "service_id": service_id,
                    "eval_id": eval_id,
                    "model": payload["model"],
                    "tokens": total_tokens,
                    "cost_usd": cost_usd,
                    "latency_ms": latency_ms,
                    "ok": True,
                }
            )
            return {
                "content": content,
                "tokens": total_tokens,
                "cost_usd": round(cost_usd, 6),
                "latency_ms": latency_ms,
                "model": payload["model"],
            }
        except Exception:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self._emit_track(
                {
                    "event": "finish",
                    "call_id": call_id,
                    "service_id": service_id,
                    "eval_id": eval_id,
                    "model": payload["model"],
                    "tokens": 0,
                    "cost_usd": 0.0,
                    "latency_ms": latency_ms,
                    "ok": False,
                }
            )
            raise


class CoachingEngine:
    """Executes and persists 3-turn Blind Student -> Verifier -> Gemma-4 Coach -> W=0 Retry traces."""

    def __init__(
        self,
        workspace_dir: Path | str | None = None,
        or_client: OpenRouterCoachClient | None = None,
        holdout_salt: str | None = None,
        holdout_pct: int | None = None,
    ) -> None:
        raw_ws = (
            Path(workspace_dir)
            if workspace_dir is not None
            else Path(os.environ.get("SKYEQL_WORKSPACE_DIR", "./workspace_skyeql"))
        )
        self.workspace_dir = raw_ws
        self.coaching_dir = self.workspace_dir / "coaching_pairs"
        self.eval_traces_dir = self.workspace_dir / "eval_traces"
        self.agi1_dpo_dir = self.workspace_dir / "agi1_dpo"
        self.robotics_rollouts_dir = self.workspace_dir / "robotics_rollouts"
        self.sealed_holdout_dir = self.workspace_dir / "sealed_holdout_10pct"
        self.quarantine_dir = self.workspace_dir / "leakage_quarantine"
        for folder in (
            self.coaching_dir,
            self.eval_traces_dir,
            self.agi1_dpo_dir,
            self.robotics_rollouts_dir,
            self.sealed_holdout_dir,
            self.quarantine_dir,
        ):
            folder.mkdir(parents=True, exist_ok=True)

        self.or_client = or_client or OpenRouterCoachClient()
        self.holdout_salt = holdout_salt
        self.holdout_pct = holdout_pct
        self._write_lock = threading.Lock()

    def _append_jsonl(self, path: Path, obj: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        line = clean_no_dashes(json.dumps(obj, ensure_ascii=False)) + "\n"
        with self._write_lock:
            with open(path, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(line)

    def quarantine_record(self, eval_id: str, seed_id: str, stage: str, violations: list[str], text: str) -> None:
        self._append_jsonl(
            self.quarantine_dir / "quarantined_prompts.jsonl",
            {
                "timestamp_utc": utc_now_iso(),
                "eval_id": eval_id,
                "seed_id": seed_id,
                "stage": stage,
                "violations": violations,
                "preview": clean_no_dashes(text[:300]),
            },
        )

    def run_episode(
        self,
        plugin: Any,
        seed: int,
        mode: str = "deterministic",
        student_model: str = "qwen/qwen3.8-flash",
        coach_model: str = "google/gemma-4-26b-a4b-it",
        persist: bool = True,
    ) -> dict[str, Any]:
        checked_student = validate_non_frontier_model(student_model)
        checked_coach = validate_non_frontier_model(coach_model)

        instance = plugin.generate_instance(int(seed))
        blind_prompt = clean_no_dashes(instance["blind_prompt"])
        secret_markers = [str(x) for x in instance.get("secret_leak_markers", [])]
        strict_leak = os.environ.get("SKYEQL_LEAKAGE_STRICT_MODE", "1").strip() != "0"

        prompt_audit = audit_prompt_leakage(blind_prompt, forbidden_literals=secret_markers)
        if not prompt_audit["clean"]:
            self.quarantine_record(plugin.eval_id, instance["seed_id"], "blind_prompt", prompt_audit["violations"], blind_prompt)
            if strict_leak:
                raise PromptLeakageError(
                    f"Prompt leakage detected for {plugin.eval_id}/{instance['seed_id']}: {prompt_audit['violations']}"
                )

        # Turn 1: Blind Student Attempt
        if mode == "live":
            s1 = self.or_client.chat(
                model=checked_student,
                messages=[{"role": "user", "content": blind_prompt}],
                max_tokens=1536,
                temperature=0.2,
                service_id="svc_multi_eval_blueprints",
                eval_id=plugin.eval_id,
            )
            turn1_response = s1["content"]
            turn1_meta = {"tokens": s1["tokens"], "cost_usd": s1["cost_usd"], "latency_ms": s1["latency_ms"]}
        else:
            turn1_response = clean_no_dashes(plugin.deterministic_student_turn1(instance))
            turn1_meta = {"tokens": len(turn1_response.split()) * 2, "cost_usd": 0.0, "latency_ms": 0.4}

        v1 = plugin.verify(instance, turn1_response)
        diagnostic = clean_no_dashes(str(v1["diagnostic"]))
        diag_audit = audit_diagnostic_leakage(diagnostic, secret_markers)
        if not diag_audit["clean"]:
            self.quarantine_record(plugin.eval_id, instance["seed_id"], "verifier_diagnostic", diag_audit["violations"], diagnostic)
            if strict_leak:
                raise PromptLeakageError(
                    f"Verifier diagnostic leaked answer for {plugin.eval_id}/{instance['seed_id']}: {diag_audit['violations']}"
                )

        # Turn 2: Non-Frontier Gemma-4 Coach Critique (<= 180 tokens, zero answer leak)
        if mode == "live":
            coach_sys = (
                "You are a concise physics and systems coach. Diagnose the exact structural invariant "
                "or physical assumption that failed in the student's attempt using at most 140 words. "
                "NEVER compute or state the final numerical answer, line number, or output literal."
            )
            coach_user = (
                f"Problem:\n{blind_prompt}\n\n"
                f"Student Attempt:\n{turn1_response}\n\n"
                f"Verifier Structural Diagnostic:\n{diagnostic}\n\n"
                "Provide a concise steering critique (under 150 tokens) explaining how to fix the method without giving the answer."
            )
            c2 = self.or_client.chat(
                model=checked_coach,
                messages=[
                    {"role": "system", "content": coach_sys},
                    {"role": "user", "content": coach_user},
                ],
                max_tokens=180,
                temperature=0.2,
                reasoning_tokens=1024,
                service_id="svc_multi_eval_blueprints",
                eval_id=plugin.eval_id,
            )
            coach_critique = truncate_to_token_cap(c2["content"], max_tokens=180)
            turn2_meta = {"tokens": c2["tokens"], "cost_usd": c2["cost_usd"], "latency_ms": c2["latency_ms"]}
        else:
            raw_hint = plugin.deterministic_coach_turn2(instance, turn1_response, v1)
            coach_critique = truncate_to_token_cap(raw_hint, max_tokens=180)
            turn2_meta = {"tokens": len(coach_critique.split()) * 2, "cost_usd": 0.0, "latency_ms": 0.3}

        coach_audit = audit_diagnostic_leakage(coach_critique, secret_markers)
        if not coach_audit["clean"] and mode != "live":
            self.quarantine_record(plugin.eval_id, instance["seed_id"], "coach_critique", coach_audit["violations"], coach_critique)
            if strict_leak:
                raise PromptLeakageError(
                    f"Coach critique leaked answer for {plugin.eval_id}/{instance['seed_id']}: {coach_audit['violations']}"
                )

        # Turn 3: Student Coached Retry (Targeting W=0)
        if mode == "live":
            retry_prompt = (
                f"{blind_prompt}\n\n"
                f"Previous Attempt:\n{turn1_response}\n\n"
                f"Verifier Diagnostic:\n{diagnostic}\n\n"
                f"Coach Steering Critique:\n{coach_critique}\n\n"
                "Now produce the corrected JSON response satisfying every physical and mathematical constraint."
            )
            s3 = self.or_client.chat(
                model=checked_student,
                messages=[{"role": "user", "content": retry_prompt}],
                max_tokens=1536,
                temperature=0.1,
                service_id="svc_multi_eval_blueprints",
                eval_id=plugin.eval_id,
            )
            turn3_response = s3["content"]
            turn3_meta = {"tokens": s3["tokens"], "cost_usd": s3["cost_usd"], "latency_ms": s3["latency_ms"]}
        else:
            turn3_response = clean_no_dashes(plugin.deterministic_student_turn3(instance, coach_critique, v1))
            turn3_meta = {"tokens": len(turn3_response.split()) * 2, "cost_usd": 0.0, "latency_ms": 0.4}

        v3 = plugin.verify(instance, turn3_response)

        try:
            min_delta = float(os.environ.get("SKYEQL_MIN_COACH_JEV_DELTA", "12.0"))
        except ValueError:
            min_delta = 12.0

        jev_initial = float(v1["jev_score"])
        jev_retry = float(v3["jev_score"])
        jev_delta = round(jev_retry - jev_initial, 4)
        w_initial = float(v1["w_residual"])
        w_retry = float(v3["w_residual"])
        certified_dpo = bool(v3["passed"] and w_retry == 0.0 and jev_delta >= min_delta)

        sealed = is_sealed_holdout(
            seed_id=instance["seed_id"],
            salt=self.holdout_salt,
            holdout_pct=self.holdout_pct,
        )

        core_record: dict[str, Any] = {
            "timestamp_utc": utc_now_iso(),
            "eval_id": plugin.eval_id,
            "tv_slot": getattr(plugin, "tv_slot", ""),
            "domain_category": getattr(plugin, "domain_category", ""),
            "seed": int(seed),
            "seed_id": instance["seed_id"],
            "mode": mode,
            "student_model": checked_student,
            "coach_model": checked_coach,
            "sealed_holdout": sealed,
            "certified_coaching_pair": certified_dpo,
            "prompt": blind_prompt,
            "rejected_turn1": turn1_response,
            "verifier_diagnostic_turn1": diagnostic,
            "coach_hint_turn2": coach_critique,
            "chosen_turn3": turn3_response,
            "metrics": {
                "jev_turn1": jev_initial,
                "jev_turn3": jev_retry,
                "jev_lift": jev_delta,
                "w_turn1": w_initial,
                "w_turn3": w_retry,
                "turn1_passed": bool(v1["passed"]),
                "turn3_passed": bool(v3["passed"]),
                "coach_word_count": len(coach_critique.split()),
            },
            "turn_usage": {
                "turn1": turn1_meta,
                "turn2": turn2_meta,
                "turn3": turn3_meta,
            },
            "telemetry": v3.get("telemetry", {}),
        }
        core_record["passport"] = compute_trace_passport(core_record)

        if persist:
            self._append_jsonl(
                self.eval_traces_dir / f"{plugin.eval_id}_traces.jsonl",
                {
                    "timestamp_utc": core_record["timestamp_utc"],
                    "eval_id": plugin.eval_id,
                    "seed_id": instance["seed_id"],
                    "sealed_holdout": sealed,
                    "certified": certified_dpo,
                    "jev_turn1": jev_initial,
                    "jev_turn3": jev_retry,
                    "jev_lift": jev_delta,
                    "w_turn3": w_retry,
                    "sha256": core_record["passport"]["sha256"],
                },
            )
            if certified_dpo:
                target_folder = self.sealed_holdout_dir if sealed else self.coaching_dir
                self._append_jsonl(target_folder / f"{plugin.eval_id}.jsonl", core_record)
            if plugin.eval_id == "robotics_suite":
                self._append_jsonl(
                    self.robotics_rollouts_dir / "robotics_25_metrics.jsonl",
                    {
                        "timestamp_utc": core_record["timestamp_utc"],
                        "seed_id": instance["seed_id"],
                        "subdomain": instance.get("subdomain", ""),
                        "sealed_holdout": sealed,
                        "w_turn3": w_retry,
                        "telemetry_25": v3.get("telemetry", {}),
                    },
                )

        return core_record
