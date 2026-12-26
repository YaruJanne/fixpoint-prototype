"""
FixPoint Workstation & BLE MQTT Simulator (Real paho-mqtt clients with LWT)
Simulates WS-01, WS-02, and WS-03 fault telemetry, 5-second heartbeats,
abrupt sensor death (firing real MQTT Last Will and Testament), and BLE RSSI streams.
"""
from __future__ import annotations

import json
import logging
import random
import ssl
import threading
import time
from typing import Dict, Optional

import paho.mqtt.client as mqtt

from edge.config import FixPointConfig
from edge.context_engine import WORKSTATIONS

log = logging.getLogger("fixpoint.sim")


class VirtualWorkstation:
    """One simulated workstation node connected to the MQTT broker with real LWT."""

    def __init__(self, ws_id: str, cfg: FixPointConfig) -> None:
        self.ws_id = ws_id
        self.info = WORKSTATIONS[ws_id]
        self.cfg = cfg
        self.ws_topic_slug = ws_id.lower().replace("-", "")  # ws01, ws02, ws03
        self.client: Optional[mqtt.Client] = None
        self.alive = False
        self.current_fault: Optional[str] = None
        self.lock = threading.Lock()

    def connect(self) -> None:
        with self.lock:
            if self.client is not None:
                try:
                    self.client.loop_stop()
                    self.client.disconnect()
                except Exception:
                    pass
            client = mqtt.Client(
                mqtt.CallbackAPIVersion.VERSION2,
                client_id=f"fixpoint-node-{self.ws_topic_slug}-{int(time.time()*1000)%10000}",
                protocol=mqtt.MQTTv311,
            )
            if self.cfg.mqtt_sim_user:
                client.username_pw_set(self.cfg.mqtt_sim_user, self.cfg.mqtt_sim_pass)
            if self.cfg.mqtt_tls:
                client.tls_set(tls_version=ssl.PROTOCOL_TLS_CLIENT)
            # Configure real MQTT Last Will and Testament (LWT)
            lwt_topic = f"fixpoint/line1/{self.ws_topic_slug}/status"
            lwt_payload = json.dumps({"ws": self.ws_id, "state": "offline", "lwt": True})
            client.will_set(lwt_topic, payload=lwt_payload, qos=1, retain=True)
            is_external = self.cfg.mqtt_host not in ("127.0.0.1", "localhost", "0.0.0.0")
            if is_external:
                def _on_conn(c, userdata, flags, rc, props=None):
                    c.publish(
                        lwt_topic,
                        json.dumps({"ws": self.ws_id, "state": "online", "ts": round(time.time(), 3)}),
                        qos=1,
                        retain=True,
                    )
                    self.publish_heartbeat()
                client.on_connect = _on_conn
                client.connect_async(self.cfg.mqtt_host, self.cfg.mqtt_port, keepalive=15)
                client.loop_start()
            else:
                client.connect(self.cfg.mqtt_host, self.cfg.mqtt_port, keepalive=15)
                client.loop_start()
                client.publish(
                    lwt_topic,
                    json.dumps({"ws": self.ws_id, "state": "online", "ts": round(time.time(), 3)}),
                    qos=1,
                    retain=True,
                )
                self.publish_heartbeat()
            self.client = client
            self.alive = True
            log.info("Virtual workstation %s connected (LWT armed)", self.ws_id)

    def publish_fault(self, fault_code: Optional[str]) -> Dict:
        with self.lock:
            if not self.alive or self.client is None:
                return {"ok": False, "error": f"{self.ws_id} is currently offline/killed"}
            self.current_fault = fault_code
            payload = {
                "ws": self.ws_id,
                "model": self.info["machine_model"],
                "fault_code": fault_code,
                "state": "stopped" if fault_code else "running",
                "ts": round(time.time(), 3),
            }
            topic = f"fixpoint/line1/{self.ws_topic_slug}/fault"
            raw = json.dumps(payload)
            self.client.publish(topic, raw, qos=1, retain=True)
            return {"ok": True, "topic": topic, "payload": payload, "bytes": len(raw.encode("utf-8"))}

    def publish_heartbeat(self) -> None:
        if not self.alive or self.client is None:
            return
        topic = f"fixpoint/line1/{self.ws_topic_slug}/heartbeat"
        payload = json.dumps({"ws": self.ws_id, "state": "stopped" if self.current_fault else "running", "ts": round(time.time(), 3)})
        try:
            self.client.publish(topic, payload, qos=0, retain=False)
        except Exception:
            pass

    def kill_abruptly(self) -> Dict:
        """Abruptly terminate raw TCP socket without MQTT DISCONNECT -> triggers broker LWT!"""
        with self.lock:
            self.alive = False
            if self.client is not None:
                try:
                    sock = self.client.socket()
                    if sock is not None:
                        sock.close()
                except Exception:
                    pass
                try:
                    self.client.loop_stop()
                except Exception:
                    pass
                self.client = None
            log.warning("Abruptly killed %s socket to trigger MQTT LWT", self.ws_id)
            return {"ok": True, "ws": self.ws_id, "action": "socket_killed_lwt_triggered"}

    def shutdown_clean(self) -> None:
        with self.lock:
            self.alive = False
            if self.client is not None:
                try:
                    self.client.loop_stop()
                    self.client.disconnect()
                except Exception:
                    pass
                self.client = None


class FactorySimulator:
    def __init__(self, cfg: FixPointConfig) -> None:
        self.cfg = cfg
        self.nodes: Dict[str, VirtualWorkstation] = {
            ws: VirtualWorkstation(ws, cfg)
            for ws in WORKSTATIONS
            if not (cfg.external_ws01 and ws == "WS-01")
        }
        self._running = False
        self._hb_thread: Optional[threading.Thread] = None
        self.ble_client: Optional[mqtt.Client] = None

    def start(self) -> None:
        self._running = True
        for node in self.nodes.values():
            node.connect()
        self.ble_client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"fixpoint-ble-sim-{int(time.time()*1000)%100000}",
            protocol=mqtt.MQTTv311,
        )
        if self.cfg.mqtt_sim_user:
            self.ble_client.username_pw_set(self.cfg.mqtt_sim_user, self.cfg.mqtt_sim_pass)
        if self.cfg.mqtt_tls:
            self.ble_client.tls_set(tls_version=ssl.PROTOCOL_TLS_CLIENT)
        is_external = self.cfg.mqtt_host not in ("127.0.0.1", "localhost", "0.0.0.0")
        if is_external:
            self.ble_client.connect_async(self.cfg.mqtt_host, self.cfg.mqtt_port, keepalive=30)
        else:
            self.ble_client.connect(self.cfg.mqtt_host, self.cfg.mqtt_port, keepalive=30)
        self.ble_client.loop_start()

        self._hb_thread = threading.Thread(target=self._heartbeat_loop, daemon=True)
        self._hb_thread.start()

    def stop(self) -> None:
        self._running = False
        for node in self.nodes.values():
            node.shutdown_clean()
        if self.ble_client is not None:
            try:
                self.ble_client.loop_stop()
                self.ble_client.disconnect()
            except Exception:
                pass

    def _heartbeat_loop(self) -> None:
        while self._running:
            time.sleep(5.0)
            for node in self.nodes.values():
                if node.alive:
                    node.publish_heartbeat()

    def trigger_fault(self, ws: str, fault_code: Optional[str]) -> Dict:
        ws = ws.upper()
        if ws not in self.nodes:
            return {"ok": False, "error": f"Unknown workstation {ws}"}
        return self.nodes[ws].publish_fault(fault_code)

    def kill_station(self, ws: str) -> Dict:
        ws = ws.upper()
        if ws not in self.nodes:
            return {"ok": False, "error": f"Unknown workstation {ws}"}
        return self.nodes[ws].kill_abruptly()

    def revive_station(self, ws: str) -> Dict:
        ws = ws.upper()
        if ws not in self.nodes:
            return {"ok": False, "error": f"Unknown workstation {ws}"}
        self.nodes[ws].connect()
        return {"ok": True, "ws": ws, "action": "revived"}

    def publish_ble_readings(self, readings: Dict[str, float], tag_id: str = "TECH-SHIFT-04") -> Dict:
        if self.ble_client is None:
            return {"ok": False, "error": "BLE simulator not connected"}
        payload = {"tag_id": tag_id, "readings": readings, "ts": round(time.time(), 3)}
        raw = json.dumps(payload)
        self.ble_client.publish("fixpoint/line1/ble/rssi", raw, qos=0)
        return {"ok": True, "readings": readings, "bytes": len(raw.encode("utf-8"))}

    def walk_to_station(self, target_ws: str, reports: int = 3) -> Dict:
        """Send 3 consecutive strong RSSI reports so Rule R1 hysteresis cleanly switches."""
        target_ws = target_ws.upper()
        if target_ws not in WORKSTATIONS:
            return {"ok": False, "error": f"Unknown workstation {target_ws}"}
        sent = []
        for _ in range(reports):
            readings = {}
            for ws in WORKSTATIONS:
                if ws == target_ws:
                    readings[ws] = round(-52.0 + random.uniform(-1.5, 1.5), 1)
                else:
                    readings[ws] = round(-72.0 + random.uniform(-2.0, 2.0), 1)
            self.publish_ble_readings(readings)
            sent.append(readings)
            time.sleep(0.08)
        return {"ok": True, "target_ws": target_ws, "reports": sent}

    def simulate_ble_ambiguity(self, ws_a: str = "WS-01", ws_b: str = "WS-02") -> Dict:
        """Send BLE readings within 1.5 dB (<3 dB threshold) to trigger R1 QR prompt."""
        readings = {}
        for ws in WORKSTATIONS:
            if ws == ws_a:
                readings[ws] = -60.5
            elif ws == ws_b:
                readings[ws] = -61.8
            else:
                readings[ws] = -78.0
        self.publish_ble_readings(readings)
        return {"ok": True, "mode": "ambiguous_under_3db", "readings": readings}

    def status_snapshot(self) -> Dict:
        return {
            ws: {"alive": node.alive, "fault_code": node.current_fault}
            for ws, node in self.nodes.items()
        }
