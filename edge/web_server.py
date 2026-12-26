"""
FixPoint Local Edge Web, SSE & Media Server (Pure Python stdlib)
Serves:
  - /               Technician Offline-First PWA
  - /simulator      Interactive Factory & Cloud Control Dashboard
  - /baseline       Credible Simpler Baseline (Shared-Drive PDF Manual Search + Timer)
  - /qr-sheet       Printable Workstation QR Sheet (FP-WS01, FP-WS02, FP-WS03)
  - /api/events     Server-Sent Events (SSE) push stream for real-time updates
  - /api/*          REST endpoints for QR confirm, noise, audit logging, and simulator controls
  - /media/*        Approved video/clip assets and WebVTT captions (with byte tracking)
"""
from __future__ import annotations

import json
import logging
import mimetypes
import queue
import socket
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from edge.config import FixPointConfig
from edge.context_engine import FixPointContextEngine
from edge.mqtt_broker import EmbeddedMQTTBroker
from edge.paths import MEDIA_DIR, PWA_DIR
from simulator.workstation_sim import FactorySimulator

log = logging.getLogger("fixpoint.http")

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/vtt", ".vtt")
mimetypes.add_type("application/json", ".json")
mimetypes.add_type("application/pdf", ".pdf")


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


class FixPointHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address,
        cfg: FixPointConfig,
        engine: FixPointContextEngine,
        broker: Optional[EmbeddedMQTTBroker],
        sim: FactorySimulator,
    ) -> None:
        super().__init__(server_address, FixPointRequestHandler)
        self.cfg = cfg
        self.engine = engine
        self.broker = broker
        self.sim = sim


class FixPointRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        log.debug("%s - %s", self.address_string(), format % args)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def _send_json(self, obj: Any, status: int = 200) -> None:
        raw = json.dumps(obj).encode("utf-8")
        self.server.engine.http_tx_bytes += len(raw)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(raw)

    def _send_file(self, path: Path, cache_control: str = "no-cache", download: bool = False) -> None:
        if not path.exists() or not path.is_file():
            self._send_json({"error": "Not found"}, status=404)
            return
        data = path.read_bytes()
        ctype, _ = mimetypes.guess_type(str(path))
        if not ctype:
            ctype = "application/octet-stream"
        self.server.engine.http_tx_bytes += len(data)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache_control)
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        engine: FixPointContextEngine = self.server.engine
        broker: Optional[EmbeddedMQTTBroker] = self.server.broker
        sim: FactorySimulator = self.server.sim

        # Static HTML routes
        if path in ("/", "/index.html"):
            return self._send_file(PWA_DIR / "index.html")
        if path in ("/hub", "/hub.html"):
            return self._send_file(PWA_DIR / "hub.html")
        if path in ("/3d", "/factory3d.html"):
            return self._send_file(PWA_DIR / "factory3d.html")
        if path in ("/simulator", "/simulator.html"):
            return self._send_file(PWA_DIR / "simulator.html")
        if path in ("/baseline", "/baseline.html"):
            return self._send_file(PWA_DIR / "baseline.html")
        if path in ("/qr-sheet", "/qr-sheet.html"):
            return self._send_file(PWA_DIR / "qr-sheet.html")
        if path in ("/styles.css", "/app.js", "/sw.js", "/manifest.webmanifest"):
            return self._send_file(PWA_DIR / path.lstrip("/"))

        # SSE real-time push stream
        if path == "/api/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            q = engine.subscribe_sse()
            try:
                while True:
                    try:
                        payload = q.get(timeout=15.0)
                        frame = f"data: {payload}\n\n".encode("utf-8")
                    except queue.Empty:
                        frame = b": heartbeat\n\n"
                    self.wfile.write(frame)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                engine.unsubscribe_sse(q)
            return

        # Cloud platform liveness probe (always 200 even during simulated C2 offline test)
        if path == "/healthz":
            return self._send_json({"ok": True, "service": "fixpoint", "ts": round(time.time(), 3)})

        # Health heartbeat (returns 503 if simulated offline C2 is active!)
        if path == "/api/health":
            if not engine.edge_reachable:
                return self._send_json({"ok": False, "edge_reachable": False}, status=503)
            return self._send_json({"ok": True, "edge_reachable": True, "ts": round(time.time(), 3)})

        if path == "/api/state":
            if not engine.edge_reachable:
                return self._send_json({"ok": False, "edge_reachable": False, "error": "Edge offline (C2 simulated)"}, status=503)
            return self._send_json(engine.get_state())

        if path == "/api/sim/overview":
            # Always reflect live MQTT broker truth (engine.machines) so faults from
            # Wokwi, MQTTX, or another laptop sync identically across /3d, /simulator, and /
            nodes_snap = sim.status_snapshot()
            for ws_id, mach in engine.machines.items():
                if ws_id in nodes_snap:
                    nodes_snap[ws_id]["fault_code"] = mach.fault_code
                    if mach.lwt_offline:
                        nodes_snap[ws_id]["alive"] = False
                else:
                    nodes_snap[ws_id] = {
                        "alive": (not mach.lwt_offline) and (mach.last_heartbeat > 0.0 or mach.state != "offline"),
                        "fault_code": mach.fault_code,
                        "external": True,
                    }
            return self._send_json(
                {
                    "state": engine.get_state(),
                    "sim_nodes": nodes_snap,
                    "broker": broker.stats() if broker else {},
                    "http_tx_bytes": engine.http_tx_bytes,
                    "recent_events": list(engine.recent_events)[:25],
                    "audit_logs": engine.get_audit_logs(20),
                    "integrity_logs": engine.get_integrity_logs(10),
                    "sim_tamper_clip_id": engine.sim_tamper_clip_id,
                    "lan_url": f"http://{get_lan_ip()}:{self.server.cfg.http_port}",
                }
            )

        if path == "/api/manifest":
            if not engine.edge_reachable:
                return self._send_json({"error": "Edge offline"}, status=503)
            return self._send_json(engine.manifest)

        if path == "/api/baseline-docs":
            return self._send_file(MEDIA_DIR / "baseline_docs" / "manuals.json")

        if path == "/api/audit":
            return self._send_json({"logs": engine.get_audit_logs(50), "integrity": engine.get_integrity_logs(20)})

        # Media assets (/media/clips/... and /media/baseline_docs/*.pdf)
        if path.startswith("/media/"):
            if not engine.edge_reachable and not path.startswith("/media/baseline_docs/"):
                return self._send_json({"error": "Edge media server offline (C2)"}, status=503)
            rel = path[len("/media/") :]
            target = (MEDIA_DIR / rel).resolve()
            if not str(target).startswith(str(MEDIA_DIR.resolve())):
                return self._send_json({"error": "Forbidden"}, status=403)
            is_dl = "download=1" in (parsed.query or "")
            return self._send_file(target, cache_control="public, max-age=600", download=is_dl)

        self._send_json({"error": f"Unknown route: {path}"}, status=404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        body = self._read_json_body()
        engine: FixPointContextEngine = self.server.engine
        sim: FactorySimulator = self.server.sim

        if path == "/api/qr-confirm":
            return self._send_json(engine.confirm_qr(str(body.get("qr", ""))))

        if path == "/api/noise":
            dba = float(body.get("noise_dba", 60.0))
            override = body.get("manual_override", None)
            return self._send_json(engine.update_noise(dba, manual_override=override))

        if path == "/api/audit":
            if not engine.edge_reachable:
                return self._send_json({"ok": False, "error": "Edge offline — queue locally"}, status=503)
            return self._send_json(engine.log_repair(body))

        if path == "/api/integrity-alert":
            return self._send_json(
                engine.log_integrity_alert(
                    str(body.get("clip_id", "UNKNOWN")),
                    str(body.get("expected_sha256", "")),
                    str(body.get("actual_sha256", "")),
                    str(body.get("action_taken", "blocked_and_fallback")),
                )
            )

        # Simulator & Cloud Control endpoints
        if path == "/api/sim/fault":
            return self._send_json(sim.trigger_fault(str(body.get("ws", "WS-01")), body.get("fault_code")))

        if path == "/api/sim/clear":
            return self._send_json(sim.trigger_fault(str(body.get("ws", "WS-01")), None))

        if path == "/api/sim/kill":
            return self._send_json(sim.kill_station(str(body.get("ws", "WS-01"))))

        if path == "/api/sim/revive":
            return self._send_json(sim.revive_station(str(body.get("ws", "WS-01"))))

        if path == "/api/sim/walk":
            return self._send_json(sim.walk_to_station(str(body.get("ws", "WS-01"))))

        if path == "/api/sim/ambiguous":
            return self._send_json(
                sim.simulate_ble_ambiguity(
                    str(body.get("ws_a", "WS-01")), str(body.get("ws_b", "WS-02"))
                )
            )

        if path == "/api/sim/bump-version":
            return self._send_json(engine.bump_clip_version(str(body.get("clip_id", "CLIP-E217"))))

        if path == "/api/sim/tamper":
            clip_id = body.get("clip_id")
            return self._send_json(engine.set_tamper_clip(clip_id if clip_id else None))

        if path == "/api/sim/toggle-edge":
            online = bool(body.get("online", True))
            return self._send_json(engine.set_edge_online(online))

        self._send_json({"error": f"Unknown POST route: {path}"}, status=404)
