"""
FixPoint Edge Context Engine (7-Entity Context Store + Adaptation Rules R1–R5 + SQLite Audit Log)
Subscribes to the MQTT broker via paho-mqtt and drives real-time manifest selection,
freshness/confidence tracking, hysteresis rules, cloud version updates, and SSE broadcasts.
"""
from __future__ import annotations

import json
import logging
import queue
import sqlite3
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

import paho.mqtt.client as mqtt

from edge.config import FixPointConfig
from edge.paths import DB_PATH

log = logging.getLogger("fixpoint.context")


WORKSTATIONS = {
    "WS-01": {"ws_id": "WS-01", "qr_code": "FP-WS01", "machine_model": "SMT-P1", "name": "SMT Pick-and-Place 1", "line_id": "line1"},
    "WS-02": {"ws_id": "WS-02", "qr_code": "FP-WS02", "machine_model": "SMT-F2", "name": "Feeder & Solder Printer 2", "line_id": "line1"},
    "WS-03": {"ws_id": "WS-03", "qr_code": "FP-WS03", "machine_model": "AOI-R3", "name": "Reflow & AOI Station 3", "line_id": "line1"},
}

QR_TO_WS = {v["qr_code"]: k for k, v in WORKSTATIONS.items()}


@dataclass
class MachineState:
    ws_id: str
    model: str
    fault_code: Optional[str] = None
    state: str = "running"  # running | stopped | offline
    last_heartbeat: float = 0.0
    lwt_offline: bool = False
    fault_published_at: float = 0.0

    def is_fresh(self, now: float, stale_sec: int) -> bool:
        if self.lwt_offline:
            return False
        if self.last_heartbeat == 0.0:
            return False
        return (now - self.last_heartbeat) <= stale_sec

    def confidence(self, now: float, stale_sec: int) -> float:
        return 1.0 if self.is_fresh(now, stale_sec) else 0.3


class FixPointContextEngine:
    def __init__(self, cfg: FixPointConfig, media_dir: Path) -> None:
        self.cfg = cfg
        self.media_dir = media_dir
        self.manifest_path = media_dir / "manifest.json"
        self.db_path = DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

        # Entity 1: Technician (pseudonymous shift tag — PDPA 2024 minimised)
        self.technician: Dict[str, Any] = {
            "tag_id": "TECH-SHIFT-04",
            "role": "SMT Maintenance Technician",
            "language_pref": "en",
            "caption_pref": "auto",
            "enrolled_at": time.time(),
        }

        # Entity 2: Technician Location (R1 smoothing & hysteresis)
        self.rssi_windows: Dict[str, Deque[tuple[float, float]]] = {
            ws: deque(maxlen=12) for ws in WORKSTATIONS
        }
        self.location_ws: Optional[str] = "WS-01"
        self.location_source: str = "init"
        self.location_confidence: float = 0.5
        self.qr_override_until: float = 0.0
        self.qr_required: bool = False
        self.ble_margin_db: float = 10.0
        self.candidate_ws: Optional[str] = None
        self.candidate_streak: int = 0

        # Entity 3 & 4: Workstations & Machines
        self.machines: Dict[str, MachineState] = {
            ws: MachineState(ws_id=ws, model=info["machine_model"])
            for ws, info in WORKSTATIONS.items()
        }

        # Entity 5: Instruction Master Manifest (from simulated cloud -> edge mirror)
        self.manifest: Dict[str, Any] = self._load_manifest()
        self.manifest_refreshed_at: float = time.time()

        # Entity 6: Environment (Ambient noise dBA from phone mic — local RMS only)
        self.noise_dba: float = 62.0
        self.noise_updated_at: float = time.time()
        self.noise_high_since: Optional[float] = None
        self.noise_low_since: Optional[float] = None
        self.noise_caption_mode: bool = False
        self.noise_manual_override: Optional[bool] = None

        # Entity 7: Network & Simulated Failure Flags
        self.edge_reachable: bool = True
        self.cloud_reachable: bool = True
        self.sim_tamper_clip_id: Optional[str] = None  # For live Rule R5 demo

        # Active decision output
        self.last_decision: Dict[str, Any] = {}
        self.last_decision_ts: float = time.time()
        self.recent_events: Deque[Dict[str, Any]] = deque(maxlen=60)

        # SSE subscribers
        self._sse_queues: List[queue.Queue] = []

        # Telemetry metrics
        self.http_tx_bytes: int = 0
        self.decision_latencies_ms: Deque[float] = deque(maxlen=300)

        # SQLite Audit DB
        self._init_db()

        # MQTT Client
        self.mqtt_client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"fixpoint-edge-engine-{int(time.time()*1000)%100000}",
            protocol=mqtt.MQTTv311,
        )
        if cfg.mqtt_edge_user:
            self.mqtt_client.username_pw_set(cfg.mqtt_edge_user, cfg.mqtt_edge_pass)
        if cfg.mqtt_tls:
            import ssl
            self.mqtt_client.tls_set(tls_version=ssl.PROTOCOL_TLS_CLIENT)
        self.mqtt_client.on_connect = self._on_connect
        self.mqtt_client.on_message = self._on_message
        self._running = False
        self._watchdog_thread: Optional[threading.Thread] = None

    def _init_db(self) -> None:
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS repair_audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tag_id TEXT NOT NULL,
                    ws_id TEXT NOT NULL,
                    fault_code TEXT NOT NULL,
                    clip_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    started_at REAL,
                    completed_at REAL,
                    duration_sec REAL,
                    offline INTEGER DEFAULT 0,
                    noise_mode INTEGER DEFAULT 0,
                    bytes_transferred INTEGER DEFAULT 0,
                    notes TEXT DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS integrity_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    clip_id TEXT NOT NULL,
                    expected_sha256 TEXT,
                    actual_sha256 TEXT,
                    action_taken TEXT
                )
                """
            )
            conn.commit()
        finally:
            conn.close()

    def _load_manifest(self) -> Dict[str, Any]:
        if self.manifest_path.exists():
            return json.loads(self.manifest_path.read_text(encoding="utf-8"))
        return {"master_version": 1, "clips": {}, "generic_fallback": {}}

    def reload_manifest(self) -> None:
        with self.lock:
            self.manifest = self._load_manifest()
            self.manifest_refreshed_at = time.time()
            self._recompute_and_broadcast("manifest_reloaded")

    def start(self) -> None:
        self._running = True
        is_external = self.cfg.mqtt_host not in ("127.0.0.1", "localhost", "0.0.0.0")
        if is_external:
            self.mqtt_client.connect_async(self.cfg.mqtt_host, self.cfg.mqtt_port, keepalive=30)
        else:
            self.mqtt_client.connect(self.cfg.mqtt_host, self.cfg.mqtt_port, keepalive=30)
        self.mqtt_client.loop_start()
        self._watchdog_thread = threading.Thread(target=self._watchdog_loop, daemon=True)
        self._watchdog_thread.start()
        self._recompute_and_broadcast("engine_started")

    def stop(self) -> None:
        self._running = False
        try:
            self.mqtt_client.loop_stop()
            self.mqtt_client.disconnect()
        except Exception:
            pass

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        log.info("Context Engine connected to MQTT broker (rc=%s)", reason_code)
        client.subscribe("fixpoint/line1/+/fault", qos=1)
        client.subscribe("fixpoint/line1/+/heartbeat", qos=0)
        client.subscribe("fixpoint/line1/+/status", qos=1)
        client.subscribe("fixpoint/line1/ble/rssi", qos=0)
        client.subscribe("fixpoint/cloud/manifest", qos=1)

    def _on_message(self, client, userdata, msg) -> None:
        recv_ts = time.time()
        try:
            data = json.loads(msg.payload.decode("utf-8"))
        except Exception:
            return

        topic = msg.topic
        with self.lock:
            if topic.endswith("/fault"):
                self._handle_fault(data, recv_ts)
            elif topic.endswith("/heartbeat"):
                self._handle_heartbeat(data, recv_ts)
            elif topic.endswith("/status"):
                self._handle_status(data, recv_ts)
            elif topic == "fixpoint/line1/ble/rssi":
                self._handle_ble_rssi(data, recv_ts)
            elif topic == "fixpoint/cloud/manifest":
                self._handle_cloud_update(data, recv_ts)

    def _record_event(self, kind: str, detail: Dict[str, Any]) -> None:
        self.recent_events.appendleft({"ts": round(time.time(), 3), "kind": kind, **detail})

    # ------------------------------------------------------------------
    # Handlers for MQTT Context Streams
    # ------------------------------------------------------------------
    def _handle_fault(self, data: Dict[str, Any], now: float) -> None:
        ws = str(data.get("ws", "")).upper()
        if ws not in self.machines:
            return
        m = self.machines[ws]
        m.model = data.get("model", m.model)
        m.fault_code = data.get("fault_code")
        m.state = data.get("state", "stopped" if m.fault_code else "running")
        m.last_heartbeat = now
        m.lwt_offline = False
        m.fault_published_at = float(data.get("ts", now))
        latency_ms = max(0.0, (now - m.fault_published_at) * 1000.0)
        if latency_ms < 5000.0:
            self.decision_latencies_ms.append(latency_ms)
        self._record_event("fault", {"ws": ws, "fault_code": m.fault_code, "state": m.state, "latency_ms": round(latency_ms, 2)})
        self._recompute_and_broadcast("fault_update")

    def _handle_heartbeat(self, data: Dict[str, Any], now: float) -> None:
        ws = str(data.get("ws", "")).upper()
        if ws not in self.machines:
            return
        m = self.machines[ws]
        was_stale = not m.is_fresh(now, self.cfg.fault_stale_sec)
        m.last_heartbeat = now
        m.lwt_offline = False
        if was_stale:
            self._record_event("heartbeat_recovered", {"ws": ws})
            self._recompute_and_broadcast("heartbeat_recovered")

    def _handle_status(self, data: Dict[str, Any], now: float) -> None:
        ws = str(data.get("ws", "")).upper()
        if ws not in self.machines:
            return
        m = self.machines[ws]
        if data.get("state") == "offline" or data.get("lwt"):
            m.lwt_offline = True
            self._record_event("sensor_lwt_offline", {"ws": ws, "reason": "MQTT Last Will fired"})
            self._recompute_and_broadcast("sensor_lwt_offline")
        elif data.get("state") == "online":
            m.lwt_offline = False
            m.last_heartbeat = now
            self._record_event("sensor_online", {"ws": ws})
            self._recompute_and_broadcast("sensor_online")

    # ------------------------------------------------------------------
    # Rule R1: BLE RSSI 6 s Smoothing + 6 dB Hysteresis + 3 dB QR Prompt
    # ------------------------------------------------------------------
    def _handle_ble_rssi(self, data: Dict[str, Any], now: float) -> None:
        # Data may be single reading {ws, rssi_dbm} or multi-station {readings: {WS-01: -55, ...}}
        if "readings" in data and isinstance(data["readings"], dict):
            for ws, rssi in data["readings"].items():
                if ws in self.rssi_windows:
                    self.rssi_windows[ws].append((now, float(rssi)))
        elif "ws" in data and "rssi_dbm" in data:
            ws = str(data["ws"]).upper()
            if ws in self.rssi_windows:
                self.rssi_windows[ws].append((now, float(data["rssi_dbm"])))

        # Keep only last 6 seconds of raw RSSI (PDPA data minimisation!)
        smoothed: Dict[str, float] = {}
        for ws, dq in self.rssi_windows.items():
            while dq and (now - dq[0][0]) > 6.0:
                dq.popleft()
            if dq:
                smoothed[ws] = sum(v for _, v in dq) / len(dq)

        if not smoothed:
            return

        ranked = sorted(smoothed.items(), key=lambda kv: kv[1], reverse=True)
        top_ws, top_rssi = ranked[0]
        second_rssi = ranked[1][1] if len(ranked) > 1 else -100.0
        margin = round(top_rssi - second_rssi, 2)
        self.ble_margin_db = margin

        # Respect active QR override (120 s TTL)
        if now < self.qr_override_until:
            self.qr_required = False
            self.location_confidence = 1.0
            return

        # Ambiguity check (< 3 dB margin -> prompt QR confirmation)
        if margin < self.cfg.ble_ambiguity_db:
            self.qr_required = True
            self.location_confidence = 0.5
            self._record_event("r1_ble_ambiguous", {"top_ws": top_ws, "margin_db": margin, "action": "prompt_qr"})
            self._recompute_and_broadcast("ble_ambiguous")
            return

        self.qr_required = False
        cur_rssi = smoothed.get(self.location_ws or "", -100.0)
        if top_ws != self.location_ws:
            if (top_rssi - cur_rssi) >= self.cfg.ble_hysteresis_db:
                if self.candidate_ws == top_ws:
                    self.candidate_streak += 1
                else:
                    self.candidate_ws = top_ws
                    self.candidate_streak = 1
                if self.candidate_streak >= self.cfg.ble_consecutive:
                    self.location_ws = top_ws
                    self.location_source = "ble_hysteresis"
                    self.location_confidence = min(0.8, round(0.5 + margin / 30.0, 2))
                    self.candidate_ws = None
                    self.candidate_streak = 0
                    self._record_event("r1_station_switch", {"ws": top_ws, "margin_db": margin})
                    self._recompute_and_broadcast("station_switched")
            else:
                self.candidate_ws = None
                self.candidate_streak = 0
        else:
            self.location_confidence = min(0.8, round(0.5 + margin / 30.0, 2))
            self.candidate_ws = None
            self.candidate_streak = 0
            self._recompute_and_broadcast("ble_smoothed")

    def confirm_qr(self, qr_text: str) -> Dict[str, Any]:
        """Apply QR workstation override (confidence 1.0, valid 120 s)."""
        code = qr_text.strip().upper()
        ws = QR_TO_WS.get(code)
        if not ws and code in WORKSTATIONS:
            ws = code
        if not ws:
            return {"ok": False, "error": f"Unknown QR code: {qr_text}"}

        now = time.time()
        with self.lock:
            self.location_ws = ws
            self.location_source = "qr_scan"
            self.location_confidence = 1.0
            self.qr_override_until = now + self.cfg.qr_ttl_sec
            self.qr_required = False
            self.candidate_ws = None
            self.candidate_streak = 0
            self._record_event("r1_qr_confirmed", {"ws": ws, "qr": code, "ttl_sec": self.cfg.qr_ttl_sec})
            self._recompute_and_broadcast("qr_confirmed")
            return {"ok": True, "ws": ws, "confidence": 1.0, "valid_until": self.qr_override_until}

    # ------------------------------------------------------------------
    # Rule R4: Ambient Noise Adaptation (>80 dBA 5s -> Captions; <70 dBA 10s -> Audio)
    # ------------------------------------------------------------------
    def update_noise(self, noise_dba: float, manual_override: Optional[bool] = None) -> Dict[str, Any]:
        now = time.time()
        with self.lock:
            self.noise_dba = round(float(noise_dba), 1)
            self.noise_updated_at = now
            if manual_override is not None:
                self.noise_manual_override = manual_override

            prev_mode = self.noise_caption_mode
            if self.noise_dba > self.cfg.noise_high_dba:
                self.noise_low_since = None
                if self.noise_high_since is None:
                    self.noise_high_since = now
                elif (now - self.noise_high_since) >= self.cfg.noise_high_sec:
                    self.noise_caption_mode = True
            elif self.noise_dba < self.cfg.noise_low_dba:
                self.noise_high_since = None
                if self.noise_low_since is None:
                    self.noise_low_since = now
                elif (now - self.noise_low_since) >= self.cfg.noise_low_sec:
                    self.noise_caption_mode = False
            else:
                # Inside 70–80 dBA hysteresis deadband: hold current state!
                self.noise_high_since = None
                self.noise_low_since = None

            effective_captions = (
                self.noise_manual_override
                if self.noise_manual_override is not None
                else self.noise_caption_mode
            )
            if self.noise_caption_mode != prev_mode:
                self._record_event(
                    "r4_noise_switch",
                    {"noise_dba": self.noise_dba, "caption_mode": self.noise_caption_mode},
                )
                self._recompute_and_broadcast("noise_mode_changed")
            return {
                "noise_dba": self.noise_dba,
                "caption_mode": effective_captions,
                "auto_caption_mode": self.noise_caption_mode,
                "manual_override": self.noise_manual_override,
            }

    # ------------------------------------------------------------------
    # Simulated Cloud Version Control & Integrity Demo Controls
    # ------------------------------------------------------------------
    def _handle_cloud_update(self, data: Dict[str, Any], now: float) -> None:
        clip_id = data.get("clip_id")
        if clip_id and clip_id in self.manifest.get("clips", {}):
            clip = self.manifest["clips"][clip_id]
            if "version" in data:
                clip["version"] = int(data["version"])
            if "superseded_versions" in data:
                clip["superseded_versions"] = list(data["superseded_versions"])
            self.manifest_refreshed_at = now
            self._record_event("cloud_version_update", {"clip_id": clip_id, "version": clip["version"]})
            self._recompute_and_broadcast("cloud_version_update")

    def bump_clip_version(self, clip_id: str) -> Dict[str, Any]:
        """Simulated cloud approval: bump version and flag prior version superseded."""
        with self.lock:
            clips = self.manifest.get("clips", {})
            if clip_id not in clips:
                return {"ok": False, "error": "Unknown clip_id"}
            clip = clips[clip_id]
            old_v = int(clip["version"])
            new_v = old_v + 1
            sup = set(clip.get("superseded_versions", []))
            sup.add(old_v)
            clip["version"] = new_v
            clip["superseded_versions"] = sorted(sup)
            clip["approved_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            self.manifest_refreshed_at = time.time()
            self._record_event("cloud_version_bump", {"clip_id": clip_id, "old_v": old_v, "new_v": new_v})
            self._recompute_and_broadcast("cloud_version_bump")
            return {"ok": True, "clip_id": clip_id, "version": new_v, "superseded_versions": clip["superseded_versions"]}

    def set_tamper_clip(self, clip_id: Optional[str]) -> Dict[str, Any]:
        with self.lock:
            self.sim_tamper_clip_id = clip_id
            self._record_event("r5_tamper_toggle", {"clip_id": clip_id})
            self._recompute_and_broadcast("tamper_toggle")
            return {"ok": True, "sim_tamper_clip_id": clip_id}

    def set_edge_online(self, online: bool) -> Dict[str, Any]:
        with self.lock:
            self.edge_reachable = online
            self._record_event("r3_edge_toggle", {"edge_reachable": online})
            self._recompute_and_broadcast("edge_toggle")
            return {"ok": True, "edge_reachable": online}

    # ------------------------------------------------------------------
    # Rule R2 + R3 + R4 + R5 Decision Computation
    # ------------------------------------------------------------------
    def _evaluate_decision(self, now: float) -> Dict[str, Any]:
        ws_id = self.location_ws or "WS-01"
        ws_info = WORKSTATIONS[ws_id]
        machine = self.machines[ws_id]
        fault_fresh = machine.is_fresh(now, self.cfg.fault_stale_sec)
        fault_conf = machine.confidence(now, self.cfg.fault_stale_sec)

        clips = self.manifest.get("clips", {})
        selected_clip = None
        fallback_reason = None
        call_supervisor = False
        stale_confirm_prompt = None

        if machine.fault_code:
            # Rule R2: Find matching clip for (model, fault_code) or fault_code
            for cid, cdata in clips.items():
                if cdata.get("fault_code") == machine.fault_code:
                    selected_clip = dict(cdata)
                    selected_clip["clip_id"] = cid
                    break

            if not fault_fresh:
                stale_confirm_prompt = (
                    f"Sensor telemetry for {ws_id} is stale (>15 s or offline). "
                    f"Is the machine still showing {machine.fault_code}?"
                )

            if selected_clip is None:
                # Unmapped fault -> generic procedure + Call Supervisor
                fallback_reason = f"No approved clip for fault {machine.fault_code}; showing generic safe procedure."
                call_supervisor = True
                selected_clip = dict(self.manifest.get("generic_fallback", {}))
                selected_clip["clip_id"] = "GENERIC-SAFE"
            elif self.sim_tamper_clip_id and selected_clip["clip_id"] == self.sim_tamper_clip_id:
                # Inject deterministic 1-char hash mismatch for live Rule R5 verification demo
                selected_clip["sha256"] = "00000000" + selected_clip["sha256"][8:]
                selected_clip["tamper_injected"] = True

        effective_captions = (
            self.noise_manual_override
            if self.noise_manual_override is not None
            else self.noise_caption_mode
        )

        # Active faults across all 3 workstations (for overview / technician banner)
        active_faults = []
        for k, m in self.machines.items():
            if m.fault_code or m.lwt_offline:
                active_faults.append(
                    {
                        "ws": k,
                        "model": m.model,
                        "fault_code": m.fault_code,
                        "state": "offline" if m.lwt_offline else m.state,
                        "fresh": m.is_fresh(now, self.cfg.fault_stale_sec),
                        "confidence": m.confidence(now, self.cfg.fault_stale_sec),
                    }
                )

        return {
            "ts": round(now, 3),
            "edge_reachable": self.edge_reachable,
            "cloud_reachable": self.cloud_reachable,
            "technician": self.technician,
            "location": {
                "ws_id": ws_id,
                "machine_model": ws_info["machine_model"],
                "station_name": ws_info["name"],
                "qr_code": ws_info["qr_code"],
                "source": self.location_source,
                "confidence": self.location_confidence,
                "ble_margin_db": self.ble_margin_db,
                "qr_required": self.qr_required,
                "qr_override_remaining_sec": max(0, int(self.qr_override_until - now)),
            },
            "machine": {
                "ws_id": ws_id,
                "model": machine.model,
                "fault_code": machine.fault_code,
                "state": "offline" if machine.lwt_offline else machine.state,
                "fresh": fault_fresh,
                "confidence": fault_conf,
                "lwt_offline": machine.lwt_offline,
                "stale_confirm_prompt": stale_confirm_prompt,
            },
            "environment": {
                "noise_dba": self.noise_dba,
                "caption_mode": effective_captions,
                "audio_muted": effective_captions,
                "vibration_cues": effective_captions,
                "manual_override": self.noise_manual_override,
                "fresh": (now - self.noise_updated_at) <= 5.0,
            },
            "instruction": selected_clip,
            "fallback_reason": fallback_reason,
            "call_supervisor": call_supervisor,
            "active_faults": active_faults,
            "manifest_refreshed_at": round(self.manifest_refreshed_at, 3),
        }

    def get_state(self) -> Dict[str, Any]:
        with self.lock:
            now = time.time()
            return self._evaluate_decision(now)

    def _recompute_and_broadcast(self, reason: str) -> None:
        now = time.time()
        state = self._evaluate_decision(now)
        state["event_reason"] = reason
        self.last_decision = state
        self.last_decision_ts = now
        payload = json.dumps(state)
        for q in list(self._sse_queues):
            try:
                q.put_nowait(payload)
            except queue.Full:
                pass

    def subscribe_sse(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=50)
        with self.lock:
            self._sse_queues.append(q)
            q.put_nowait(json.dumps(self._evaluate_decision(time.time())))
        return q

    def unsubscribe_sse(self, q: queue.Queue) -> None:
        with self.lock:
            if q in self._sse_queues:
                self._sse_queues.remove(q)

    def _watchdog_loop(self) -> None:
        """Checks every 2 s for stale faults (>15 s) or expired QR overrides (120 s)."""
        prev_stale: Dict[str, bool] = {}
        while self._running:
            time.sleep(2.0)
            now = time.time()
            changed = False
            with self.lock:
                for ws, m in self.machines.items():
                    if m.fault_code:
                        stale = not m.is_fresh(now, self.cfg.fault_stale_sec)
                        if prev_stale.get(ws) != stale:
                            prev_stale[ws] = stale
                            if stale:
                                self._record_event("r2_fault_stale", {"ws": ws, "fault_code": m.fault_code})
                            changed = True
                if changed:
                    self._recompute_and_broadcast("watchdog_stale_check")

    # ------------------------------------------------------------------
    # Audit & Integrity Logging (SQLite)
    # ------------------------------------------------------------------
    def log_repair(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        now = time.time()
        started = float(entry.get("started_at") or now)
        completed = float(entry.get("completed_at") or now)
        duration = round(max(0.0, completed - started), 2)
        conn = sqlite3.connect(self.db_path)
        try:
            cur = conn.execute(
                """
                INSERT INTO repair_audit_log
                (tag_id, ws_id, fault_code, clip_id, version, started_at, completed_at, duration_sec, offline, noise_mode, bytes_transferred, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.get("tag_id", self.technician["tag_id"]),
                    entry.get("ws_id", self.location_ws or "WS-01"),
                    entry.get("fault_code", "UNKNOWN"),
                    entry.get("clip_id", "UNKNOWN"),
                    int(entry.get("version", 1)),
                    started,
                    completed,
                    duration,
                    1 if entry.get("offline") else 0,
                    1 if entry.get("noise_mode") else 0,
                    int(entry.get("bytes_transferred", 0)),
                    str(entry.get("notes", "")),
                ),
            )
            conn.commit()
            row_id = cur.lastrowid
        finally:
            conn.close()
        with self.lock:
            self._record_event("repair_logged", {"id": row_id, "ws": entry.get("ws_id"), "clip_id": entry.get("clip_id"), "version": entry.get("version"), "offline": bool(entry.get("offline"))})
            self._recompute_and_broadcast("repair_logged")
        return {"ok": True, "id": row_id}

    def log_integrity_alert(self, clip_id: str, expected: str, actual: str, action: str) -> Dict[str, Any]:
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "INSERT INTO integrity_events (ts, clip_id, expected_sha256, actual_sha256, action_taken) VALUES (?, ?, ?, ?, ?)",
                (time.time(), clip_id, expected, actual, action),
            )
            conn.commit()
        finally:
            conn.close()
        with self.lock:
            self._record_event("r5_integrity_blocked", {"clip_id": clip_id, "action": action})
            self._recompute_and_broadcast("integrity_blocked")
        return {"ok": True}

    def get_audit_logs(self, limit: int = 30) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                "SELECT * FROM repair_audit_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_integrity_logs(self, limit: int = 20) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                "SELECT * FROM integrity_events ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
