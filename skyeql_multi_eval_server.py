"""SkyeQL Unified Multi-Eval Blueprint & Coaching HTTP Daemon (Port 9110)."""

from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import urllib.parse
import urllib.request
from typing import Any

from plugins import (
    CoachingEngine,
    FrontierModelBlockedError,
    PromptLeakageError,
    ROBOTICS_25_TELEMETRY_SPECS,
    clean_no_dashes,
    compute_25_robotics_telemetry,
    load_all_plugins,
)


MAX_BODY_BYTES = 262_144


class MultiEvalHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, addr: tuple[str, int], workspace_dir: Path) -> None:
        self.workspace_dir = Path(workspace_dir)
        self.plugins = load_all_plugins()
        self.engine = CoachingEngine(workspace_dir=self.workspace_dir)
        super().__init__(addr, MultiEvalRequestHandler)


class MultiEvalRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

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
            self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Body out of bounds"})
            return None
        if length == 0:
            return {}
        try:
            parsed = json.loads(self.rfile.read(length).decode("utf-8", errors="replace"))
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON body"})
            return None

    def _count_jsonl(self, folder: Path) -> int:
        if not folder.exists():
            return 0
        total = 0
        for fp in folder.glob("*.jsonl"):
            try:
                with open(fp, "r", encoding="utf-8") as fh:
                    total += sum(1 for line in fh if line.strip())
            except OSError:
                pass
        return total

    def _relay_event(self, record: dict[str, Any]) -> None:
        hub_url = os.environ.get("SKYEQL_PUBLIC_HUB_URL", "").strip()
        if not hub_url:
            return
        compact = {
            "pod_id": os.environ.get("RUNPOD_POD_ID", "local-pod"),
            "service": "skyeql_multi_eval_server",
            "eval_id": record.get("eval_id", ""),
            "seed_id": record.get("seed_id", ""),
            "certified": bool(record.get("certified_coaching_pair")),
            "sealed_holdout": bool(record.get("sealed_holdout")),
            "jev_lift": record.get("metrics", {}).get("jev_lift", 0.0),
            "w_turn3": record.get("metrics", {}).get("w_turn3", 1.0),
            "sha256": record.get("passport", {}).get("sha256", ""),
        }
        headers = {"Content-Type": "application/json"}
        worker_tok = os.environ.get("SKYEQL_WORKER_TOKEN", "").strip()
        if worker_tok:
            headers["Authorization"] = f"Bearer {worker_tok}"
        req = urllib.request.Request(
            hub_url.rstrip("/") + "/api/pod_relay/event",
            data=json.dumps(compact).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=2.5):
                pass
        except Exception:
            pass

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        srv: MultiEvalHTTPServer = self.server  # type: ignore[assignment]

        if path == "/api/health":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "service": "skyeql_multi_eval_server",
                    "plugins": sorted(srv.plugins.keys()),
                    "coaching_pairs_count": self._count_jsonl(srv.engine.coaching_dir),
                    "sealed_holdout_count": self._count_jsonl(srv.engine.sealed_holdout_dir),
                    "workspace_dir": str(srv.workspace_dir),
                },
            )
            return

        if path == "/api/plugins":
            items = []
            for eid, plug in srv.plugins.items():
                items.append(
                    {
                        "eval_id": eid,
                        "tv_slot": getattr(plug, "tv_slot", ""),
                        "domain_category": getattr(plug, "domain_category", ""),
                        "display_name": getattr(plug, "display_name", eid),
                    }
                )
            self._send_json(HTTPStatus.OK, {"ok": True, "plugins": items})
            return

        if path == "/api/robotics/telemetry_schema":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "count": len(ROBOTICS_25_TELEMETRY_SPECS),
                    "specs": ROBOTICS_25_TELEMETRY_SPECS,
                    "sample": compute_25_robotics_telemetry(),
                },
            )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown GET route"})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        srv: MultiEvalHTTPServer = self.server  # type: ignore[assignment]

        body = self._read_json()
        if body is None:
            return

        if path == "/api/eval/run":
            eval_id = str(body.get("eval_id", "all")).strip()
            mode = str(body.get("mode", "deterministic")).strip()
            seed_start = int(body.get("seed", 100))
            count = max(1, min(50, int(body.get("count", 1))))
            student_model = str(body.get("student_model", "qwen/qwen3.8-flash"))
            coach_model = str(body.get("coach_model", "google/gemma-4-26b-a4b-it"))

            target_plugins = (
                list(srv.plugins.values())
                if eval_id == "all"
                else ([srv.plugins[eval_id]] if eval_id in srv.plugins else [])
            )
            if not target_plugins:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Unknown plugin eval_id: {eval_id}"})
                return

            results: list[dict[str, Any]] = []
            try:
                for plug in target_plugins:
                    for offset in range(count):
                        ep = srv.engine.run_episode(
                            plugin=plug,
                            seed=seed_start + offset,
                            mode=mode,
                            student_model=student_model,
                            coach_model=coach_model,
                            persist=True,
                        )
                        self._relay_event(ep)
                        results.append(ep)
            except (FrontierModelBlockedError, PromptLeakageError, ValueError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})
                return

            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "episodes_run": len(results),
                    "certified_count": sum(1 for r in results if r["certified_coaching_pair"]),
                    "sealed_holdout_count": sum(1 for r in results if r["sealed_holdout"]),
                    "results": results,
                },
            )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown POST route"})


def main() -> None:
    parser = argparse.ArgumentParser(description="SkyeQL Unified Multi-Eval Blueprint Server")
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("SKYEQL_MULTI_EVAL_PORT", "9110")),
    )
    parser.add_argument(
        "--workspace",
        type=str,
        default=os.environ.get("SKYEQL_WORKSPACE_DIR", "/workspace/skyeql" if os.name != "nt" else "./workspace_skyeql"),
    )
    args = parser.parse_args()
    srv = MultiEvalHTTPServer(("0.0.0.0", args.port), Path(args.workspace))
    print(f"skyeql_multi_eval_server listening on http://0.0.0.0:{args.port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
