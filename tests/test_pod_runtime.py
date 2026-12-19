"""Unit and integration tests for Skyeql-Pod-Runtime supervisor, coaching core, and 6 verifier plugins."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from plugins import (  # noqa: E402
    CoachingEngine,
    FrontierModelBlockedError,
    PromptLeakageError,
    ROBOTICS_25_TELEMETRY_SPECS,
    audit_prompt_leakage,
    build_openrouter_payload,
    compute_25_robotics_telemetry,
    is_sealed_holdout,
    load_all_plugins,
    validate_non_frontier_model,
)
from skyeql_multi_eval_server import MultiEvalHTTPServer  # noqa: E402
from skyeql_pod_supervisor import MASTER_ENV_SPEC, PodSupervisorHTTPServer  # noqa: E402


def _http_json(
    url: str,
    method: str = "GET",
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict]:
    hdrs = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        return exc.code, json.loads(raw) if raw.strip().startswith("{") else {"raw": raw}


class TestPodRuntime(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name) / "workspace"
        self._saved_env = dict(os.environ)

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._saved_env)
        self._tmp.cleanup()

    def test_frontier_blocker_and_zero_data_collection(self) -> None:
        allowed_models = [
            "google/gemma-4-26b-a4b-it",
            "deepseek/deepseek-v4.1-flash",
            "qwen/qwen3.8-flash",
            "meta-llama/llama-3.3-70b-instruct",
            "mistralai/mistral-small-24b",
            "nvidia/llama-3.1-nemotron-70b",
        ]
        for m in allowed_models:
            self.assertEqual(validate_non_frontier_model(m), m)
            payload = build_openrouter_payload(m, [{"role": "user", "content": "Hello"}], max_tokens=256)
            self.assertEqual(payload["provider"], {"data_collection": "deny"})

        blocked_models = [
            "claude-3-7-sonnet",
            "anthropic/claude-sonnet-4",
            "gpt-4o",
            "gpt-4.1-mini",
            "openai/gpt-4o-mini",
            "openai/o1-preview",
            "o1-mini",
            "o3-mini",
            "o4-mini",
        ]
        for bad in blocked_models:
            with self.assertRaises(FrontierModelBlockedError, msg=f"Expected block on {bad}"):
                validate_non_frontier_model(bad)

    def test_prompt_leakage_scrubber(self) -> None:
        clean_res = audit_prompt_leakage("Compute vessel equilibrium temperature after 120 seconds of cooling.")
        self.assertTrue(clean_res["clean"])

        for leaked_word in ("Starbucks", "Vision-Rail", "SAIF", "Edgecalc", "SPRE", "SkyeQL"):
            res = audit_prompt_leakage(f"Solve this {leaked_word} benchmark item.")
            self.assertFalse(res["clean"])

    def test_all_six_plugins_deterministic_coaching_and_25_robotics_metrics(self) -> None:
        plugins = load_all_plugins()
        self.assertEqual(
            set(plugins.keys()),
            {"mocha_physics", "vision_rail", "saif_fim_dsr", "telephone_10hop", "edgecalc_fp64", "robotics_suite", "pos_dependency"},
        )

        engine = CoachingEngine(workspace_dir=self.ws, holdout_salt="unit-salt", holdout_pct=10)

        # Test multiple seeds per plugin (including all 5 robotics sub-domains via seeds 0..4)
        for eval_id, plugin in plugins.items():
            seeds = range(5) if eval_id == "robotics_suite" else range(3)
            for s in seeds:
                ep = engine.run_episode(
                    plugin=plugin,
                    seed=s,
                    mode="deterministic",
                    student_model="qwen/qwen3.8-flash",
                    coach_model="google/gemma-4-26b-a4b-it",
                    persist=True,
                )
                self.assertFalse(ep["metrics"]["turn1_passed"], f"{eval_id} seed {s} Turn 1 should fail")
                self.assertTrue(ep["metrics"]["turn3_passed"], f"{eval_id} seed {s} Turn 3 should pass")
                self.assertEqual(ep["metrics"]["w_turn3"], 0.0)
                self.assertGreaterEqual(ep["metrics"]["jev_lift"], 12.0)
                self.assertTrue(ep["certified_coaching_pair"])
                self.assertLessEqual(ep["metrics"]["coach_word_count"], 180)
                self.assertEqual(len(ep["passport"]["sha256"]), 64)
                self.assertTrue(audit_prompt_leakage(ep["prompt"])["clean"])
                self.assertNotIn("\u2014", ep["prompt"])
                self.assertNotIn("\u2013", ep["prompt"])

                if eval_id == "robotics_suite":
                    self.assertEqual(len(ep["telemetry"]), 25)
                    expected_keys = {item["key"] for item in ROBOTICS_25_TELEMETRY_SPECS}
                    self.assertEqual(set(ep["telemetry"].keys()), expected_keys)

        sample_25 = compute_25_robotics_telemetry()
        self.assertEqual(len(sample_25), 25)

    def test_10pct_holdout_split_determinism(self) -> None:
        salt = "holdout-verification-salt-2026"
        holdouts = sum(1 for i in range(1000) if is_sealed_holdout(f"seed_{i}", salt=salt, holdout_pct=10))
        # Across 1000 SHA-256 hashes, 10% bucket falls tightly near 100
        self.assertGreaterEqual(holdouts, 70)
        self.assertLessEqual(holdouts, 135)
        # Deterministic across repeated calls
        self.assertEqual(
            is_sealed_holdout("seed_42", salt=salt, holdout_pct=10),
            is_sealed_holdout("seed_42", salt=salt, holdout_pct=10),
        )

    def test_supervisor_routes_auth_allocation_and_sealed_export(self) -> None:
        secret_admin = "pod-secret-admin-token-xyz987"
        secret_or_key = "sk-or-v1-TOP-SECRET-NEVER-LEAK-THIS"
        os.environ["SKYEQL_POD_ADMIN_TOKEN"] = secret_admin
        os.environ["OPENROUTER_API_KEY"] = secret_or_key
        os.environ["RUNPOD_POD_ID"] = "pod_test_7788"

        # Seed coaching pairs including both normal and sealed holdout records
        engine = CoachingEngine(workspace_dir=self.ws, holdout_salt="export-salt", holdout_pct=25)
        plug = load_all_plugins()["edgecalc_fp64"]
        for s in range(20):
            engine.run_episode(plugin=plug, seed=s, mode="deterministic", persist=True)

        srv = PodSupervisorHTTPServer(("127.0.0.1", 0), self.ws, start_heartbeat=False)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        try:
            base = f"http://127.0.0.1:{port}"
            # 1. Unauthorized without token
            code, _ = _http_json(f"{base}/api/supervisor/health")
            self.assertEqual(code, 401)

            auth_hdr = {"Authorization": f"Bearer {secret_admin}"}

            # 2. Health checklist boolean-only & zero secret leakage
            code, health = _http_json(f"{base}/api/supervisor/health", headers=auth_hdr)
            self.assertEqual(code, 200)
            self.assertEqual(health["pod_id"], "pod_test_7788")
            self.assertGreaterEqual(health["env_checklist"]["total_count"], 64)
            self.assertTrue(health["env_checklist"]["boolean_status"]["OPENROUTER_API_KEY"])
            self.assertFalse(health["env_checklist"]["boolean_status"]["WANDB_API_KEY"])
            raw_health_str = json.dumps(health)
            self.assertNotIn(secret_or_key, raw_health_str)
            self.assertNotIn(secret_admin, raw_health_str)

            # 3. Claim pod
            code, claimed = _http_json(
                f"{base}/api/supervisor/claim",
                method="POST",
                body={
                    "hub_url": "https://skyeql-evalbuilder-production.up.railway.app",
                    "or_preset": "preset_robotics_sim",
                    "daily_cap_usd": 15.0,
                    "holdout_pct": 10,
                    "when_finished": "stop_pod",
                },
                headers=auth_hdr,
            )
            self.assertEqual(code, 200)
            self.assertEqual(claimed["claim"]["or_preset"], "preset_robotics_sim")
            self.assertEqual(claimed["claim"]["when_finished"], "stop_pod")

            # 4. Apply services (dry_run mode so test exits cleanly with zero orphan processes)
            code, applied = _http_json(
                f"{base}/api/supervisor/services/apply",
                method="POST",
                body={
                    "dry_run": True,
                    "services": {
                        "svc_multi_eval_blueprints": {"enabled": True, "workers": 1, "threads": 2},
                        "svc_agi1_coach": {"enabled": True, "workers": 2, "threads": 3},
                    },
                },
                headers=auth_hdr,
            )
            self.assertEqual(code, 200)
            self.assertEqual(applied["applied"]["svc_agi1_coach"]["allocated_threads"], 6)
            self.assertEqual(applied["applied"]["svc_agi1_coach"]["pinned_env"]["OMP_NUM_THREADS"], "3")

            # 5. OR call tracking
            _http_json(
                f"{base}/api/supervisor/or_track",
                method="POST",
                body={"event": "start", "call_id": "c1", "service_id": "svc_agi1_coach", "model": "qwen/qwen3.8-flash"},
                headers=auth_hdr,
            )
            _http_json(
                f"{base}/api/supervisor/or_track",
                method="POST",
                body={"event": "start", "call_id": "c2", "service_id": "svc_agi1_coach", "model": "qwen/qwen3.8-flash"},
                headers=auth_hdr,
            )
            code, trk = _http_json(
                f"{base}/api/supervisor/or_track",
                method="POST",
                body={"event": "finish", "call_id": "c1", "service_id": "svc_agi1_coach", "cost_usd": 0.0125, "latency_ms": 840.0},
                headers=auth_hdr,
            )
            self.assertEqual(code, 200)
            self.assertEqual(trk["or_queue"]["in_flight"], 1)
            self.assertEqual(trk["or_queue"]["rpm_1m"], 2)
            self.assertAlmostEqual(trk["or_queue"]["spend_today_usd"], 0.0125, places=5)

            # 6. Allocation & <4KB compact heartbeat check
            code, alloc = _http_json(f"{base}/api/supervisor/allocation", headers=auth_hdr)
            self.assertEqual(code, 200)
            self.assertEqual(alloc["cpu"]["threads_allocated"], 8)
            for bucket in (
                "coaching_pairs",
                "eval_traces",
                "agi1_dpo",
                "robotics_rollouts",
                "sealed_holdout_10pct",
                "leakage_quarantine",
                "hf_cache",
                "free_bytes",
            ):
                self.assertIn(bucket, alloc["workspace"])

            compact_hb = srv.state.build_compact_heartbeat()
            self.assertLess(len(json.dumps(compact_hb).encode("utf-8")), 4096)

            # 7. Export bundle excludes sealed_holdout_10pct by default, includes with ?include_sealed=1 + admin token
            req_pub = urllib.request.Request(f"{base}/api/supervisor/export_bundle", headers=auth_hdr)
            with urllib.request.urlopen(req_pub, timeout=5.0) as resp:
                pub_lines = [json.loads(line) for line in resp.read().decode("utf-8").splitlines() if line.strip()]
            self.assertTrue(len(pub_lines) > 0)
            self.assertTrue(all(not row["sealed_holdout"] for row in pub_lines))

            req_all = urllib.request.Request(f"{base}/api/supervisor/export_bundle?include_sealed=1", headers=auth_hdr)
            with urllib.request.urlopen(req_all, timeout=5.0) as resp:
                all_lines = [json.loads(line) for line in resp.read().decode("utf-8").splitlines() if line.strip()]
            self.assertEqual(len(all_lines), 20)
            self.assertGreater(len(all_lines), len(pub_lines))
        finally:
            srv.shutdown()
            srv.server_close()

    def test_multi_eval_http_server_routes(self) -> None:
        srv = MultiEvalHTTPServer(("127.0.0.1", 0), self.ws)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            base = f"http://127.0.0.1:{port}"
            code, health = _http_json(f"{base}/api/health")
            self.assertEqual(code, 200)
            self.assertEqual(len(health["plugins"]), 7)

            code, schema = _http_json(f"{base}/api/robotics/telemetry_schema")
            self.assertEqual(code, 200)
            self.assertEqual(schema["count"], 25)

            code, run_res = _http_json(
                f"{base}/api/eval/run",
                method="POST",
                body={"eval_id": "all", "mode": "deterministic", "seed": 10, "count": 1},
            )
            self.assertEqual(code, 200)
            self.assertEqual(run_res["episodes_run"], 7)
            self.assertEqual(run_res["certified_count"], 7)

            # Verify frontier model is rejected over HTTP too
            code, bad_res = _http_json(
                f"{base}/api/eval/run",
                method="POST",
                body={"eval_id": "mocha_physics", "mode": "deterministic", "student_model": "openai/gpt-4o"},
            )
            self.assertEqual(code, 400)
            self.assertFalse(bad_res["ok"])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_template_json_and_zero_unicode_dashes_across_repo(self) -> None:
        tpl_path = ROOT_DIR / "runpod_universal_template.json"
        tpl = json.loads(tpl_path.read_text(encoding="utf-8"))
        env_map = {entry["key"]: entry["value"] for entry in tpl["env"]}
        self.assertEqual(len(env_map), len(MASTER_ENV_SPEC))
        self.assertGreaterEqual(len(env_map), 64)
        self.assertEqual(env_map["OPENROUTER_API_KEY"], "{{ RUNPOD_SECRET_OPENROUTER_API_KEY }}")
        self.assertEqual(env_map["RUNPOD_API_KEY"], "{{ RUNPOD_SECRET_RUNPOD_API_KEY }}")
        self.assertEqual(env_map["SKYEQL_POD_ADMIN_TOKEN"], "{{ RUNPOD_SECRET_SKYEQL_POD_ADMIN_TOKEN }}")
        self.assertEqual(env_map["MUJOCO_GL"], "egl")
        self.assertEqual(env_map["PYOPENGL_PLATFORM"], "egl")
        self.assertEqual(env_map["OMP_NUM_THREADS"], "2")

        # Scan all source, markdown, json, dockerfile, and shell files for zero em/en dashes
        # Exclude this test file's own literal escape check by checking decoded characters
        checked_files = 0
        for fp in ROOT_DIR.rglob("*"):
            if not fp.is_file() or "__pycache__" in fp.parts or ".git" in fp.parts:
                continue
            if fp.suffix in (".py", ".json", ".md", ".sh") or fp.name in ("Dockerfile", ".gitignore"):
                content = fp.read_text(encoding="utf-8")
                self.assertNotIn(chr(0x2014), content, f"Em dash found in {fp}")
                self.assertNotIn(chr(0x2013), content, f"En dash found in {fp}")
                checked_files += 1
        self.assertGreaterEqual(checked_files, 12)

    def test_leakage_quarantine_blocks_tainted_prompt(self) -> None:
        class LeakyDummyPlugin:
            eval_id = "leaky_dummy"

            def generate_instance(self, seed: int) -> dict:
                return {
                    "seed_id": f"bad_{seed}",
                    "blind_prompt": "Solve this Starbucks Vision-Rail internal test.",
                    "secret_leak_markers": ["SECRET42"],
                }

        engine = CoachingEngine(workspace_dir=self.ws)
        with self.assertRaises(PromptLeakageError):
            engine.run_episode(plugin=LeakyDummyPlugin(), seed=1, mode="deterministic", persist=True)

        qfile = self.ws / "leakage_quarantine" / "quarantined_prompts.jsonl"
        self.assertTrue(qfile.exists())
        rows = [json.loads(line) for line in qfile.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["eval_id"], "leaky_dummy")

    def test_heartbeat_delivery_to_mock_hub(self) -> None:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        received: list[dict] = []

        class MockHubHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def do_POST(self) -> None:
                ln = int(self.headers.get("Content-Length", "0"))
                received.append(json.loads(self.rfile.read(ln).decode("utf-8")))
                resp_body = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp_body)))
                self.end_headers()
                self.wfile.write(resp_body)

        hub_srv = ThreadingHTTPServer(("127.0.0.1", 0), MockHubHandler)
        hub_port = hub_srv.server_address[1]
        ht = threading.Thread(target=hub_srv.serve_forever, daemon=True)
        ht.start()

        sup_srv = PodSupervisorHTTPServer(("127.0.0.1", 0), self.ws, start_heartbeat=False)
        try:
            sup_srv.state.apply_claim({"hub_url": f"http://127.0.0.1:{hub_port}", "or_preset": "preset_coach_dpo"})
            ok = sup_srv.state.push_heartbeat_once()
            self.assertTrue(ok)
            self.assertEqual(len(received), 1)
            self.assertEqual(received[0]["or_preset"], "preset_coach_dpo")
            self.assertIn("or_queue", received[0])
            self.assertIn("workspace", received[0])
        finally:
            sup_srv.server_close()
            hub_srv.shutdown()
            hub_srv.server_close()

    def test_supervisor_vllm_routes_and_frontier_firewall(self) -> None:
        os.environ["SKYEQL_POD_ADMIN_TOKEN"] = "pod-vllm-test-token"
        srv = PodSupervisorHTTPServer(("127.0.0.1", 0), self.ws, start_heartbeat=False)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            base = f"http://127.0.0.1:{port}"
            hdr = {"Authorization": "Bearer pod-vllm-test-token"}

            code, h0 = _http_json(f"{base}/api/supervisor/vllm/health", headers=hdr)
            self.assertEqual(code, 200)
            self.assertEqual(h0["port"], 8001)

            # Frontier model must be blocked with 400
            code_bad, bad_res = _http_json(
                f"{base}/api/supervisor/vllm/start",
                method="POST",
                body={"model": "anthropic/claude-3-7-sonnet", "dry_run": True},
                headers=hdr,
            )
            self.assertEqual(code_bad, 400)
            self.assertIn("blocked frontier model", bad_res["error"])

            # Open-weight Gemma-4 / Llama-3.3 starts cleanly in dry_run
            code_ok, start_res = _http_json(
                f"{base}/api/supervisor/vllm/start",
                method="POST",
                body={
                    "model": "meta-llama/Llama-3.3-70B-Instruct",
                    "port": 8001,
                    "max_model_len": 16384,
                    "max_num_seqs": 64,
                    "enable_prefix_caching": True,
                    "enable_lora": True,
                    "dry_run": True,
                },
                headers=hdr,
            )
            self.assertEqual(code_ok, 200)
            self.assertTrue(start_res["ok"])
            self.assertIn("--enable-prefix-caching", start_res["cmd"])
            self.assertEqual(start_res["vllm"]["model"], "meta-llama/Llama-3.3-70B-Instruct")

            code_stop, stop_res = _http_json(f"{base}/api/supervisor/vllm/stop", method="POST", body={}, headers=hdr)
            self.assertEqual(code_stop, 200)
            self.assertTrue(stop_res["ok"])
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
