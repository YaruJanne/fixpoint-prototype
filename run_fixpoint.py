"""
FixPoint One-Command Launcher (MITM 5423 — Assignment 2 Prototype)
Starts:
  1. Media & SHA-256 Manifest + QR Code SVG generator
  2. Embedded MQTT 3.1.1 Broker (auth, per-topic ACLs, QoS 1, retained, LWT)
  3. Edge Context Engine (7 entities, Rules R1–R5, SQLite audit DB)
  4. Virtual Workstations WS-01/WS-02/WS-03 + BLE RSSI Simulator (paho-mqtt)
  5. Local Edge Web/SSE/Media Server (Technician PWA, Simulator Control, Baseline PDF, QR Sheet)

Usage:
  python run_fixpoint.py
  python run_fixpoint.py --demo      (also triggers initial Fault E-217 on WS-01)
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
import threading
import time
import webbrowser
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from edge.config import load_config
from edge.context_engine import FixPointContextEngine
from edge.mqtt_broker import EmbeddedMQTTBroker
from edge.paths import MEDIA_DIR
from edge.web_server import FixPointHTTPServer, get_lan_ip
from media.generate_media import generate_all
from simulator.workstation_sim import FactorySimulator


def _run_broker_loop(broker: EmbeddedMQTTBroker, ready_evt: threading.Event) -> None:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    async def runner():
        await broker.start()
        ready_evt.set()
        try:
            while True:
                await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            await broker.stop()

    try:
        loop.run_until_complete(runner())
    except KeyboardInterrupt:
        pass
    finally:
        loop.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run FixPoint Edge Prototype")
    parser.add_argument("--demo", action="store_true", help="Auto-trigger Fault E-217 on WS-01 after startup")
    parser.add_argument("--external-broker", action="store_true", help="Skip embedded MQTT broker and connect to external Mosquitto/HiveMQ Cloud")
    parser.add_argument("--wokwi-ws01", action="store_true", help="Let Wokwi/physical ESP32 drive WS-01 while Python simulates WS-02, WS-03 & BLE")
    parser.add_argument("--open", default=None, help="Comma-separated paths to open in browser once server is listening (e.g. /hub or /3d,/)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open the web browser on startup")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    log = logging.getLogger("fixpoint.main")

    cfg = load_config()
    if args.wokwi_ws01:
        cfg = replace(cfg, external_ws01=True)
    use_external_broker = args.external_broker or cfg.mqtt_host.strip() not in ("127.0.0.1", "localhost", "0.0.0.0")
    if not use_external_broker and (not cfg.mqtt_edge_user or not cfg.mqtt_sim_user):
        cfg = replace(
            cfg,
            mqtt_edge_user=cfg.mqtt_edge_user or "fixpoint_edge",
            mqtt_edge_pass=cfg.mqtt_edge_pass or "change_me_local_dev",
            mqtt_sim_user=cfg.mqtt_sim_user or "fixpoint_ws",
            mqtt_sim_pass=cfg.mqtt_sim_pass or "change_me_ws_dev",
        )
    if cfg.using_default_creds:
        log.warning("No local .env found; using development defaults from .env.example (copy .env.example to .env to customise credentials).")

    # Step 1: Ensure media clips, SHA-256 manifest, baseline pack & QR SVGs exist
    generate_all()

    # Step 2: Start Embedded MQTT 3.1.1 Broker (with Auth + ACLs + LWT)
    broker = None
    if not use_external_broker:
        users = {
            cfg.mqtt_edge_user: cfg.mqtt_edge_pass,
            cfg.mqtt_sim_user: cfg.mqtt_sim_pass,
        }
        acls = {
            cfg.mqtt_edge_user: {"pub": ["fixpoint/#"], "sub": ["fixpoint/#"]},
            cfg.mqtt_sim_user: {
                "pub": ["fixpoint/line1/#"],
                "sub": ["fixpoint/line1/#"],
            },
        }
        broker = EmbeddedMQTTBroker(cfg.mqtt_host, cfg.mqtt_port, users=users, acls=acls)
        ready = threading.Event()
        t_broker = threading.Thread(target=_run_broker_loop, args=(broker, ready), daemon=True)
        t_broker.start()
        ready.wait(timeout=5.0)

    # Step 3: Start Context Engine (Rules R1–R5)
    engine = FixPointContextEngine(cfg, MEDIA_DIR)
    engine.start()
    time.sleep(0.3)

    # Step 4: Start Virtual Workstations & BLE Simulator (real paho-mqtt clients with LWT)
    sim = FactorySimulator(cfg)
    sim.start()
    time.sleep(0.3)

    if args.demo:
        if not cfg.external_ws01:
            sim.trigger_fault("WS-01", "E-217")
        sim.walk_to_station("WS-01", reports=3)

    # Step 5: Start Local HTTP / SSE / Media Server
    httpd = FixPointHTTPServer((cfg.http_host, cfg.http_port), cfg, engine, broker, sim)
    lan_ip = get_lan_ip()

    print("\n" + "=" * 72)
    print("  FIXPOINT EDGE PROTOTYPE IS RUNNING  (Press Ctrl+C to stop)")
    print("=" * 72)
    print(f"  Visual Home Hub (Start!) : http://localhost:{cfg.http_port}/hub")
    print(f"  3D Factory & Data Twin   : http://localhost:{cfg.http_port}/3d")
    print(f"  Technician PWA (this PC) : http://localhost:{cfg.http_port}/")
    print(f"  Technician PWA (Wi-Fi)   : http://{lan_ip}:{cfg.http_port}/hub")
    print(f"  Simulator Control Panel  : http://localhost:{cfg.http_port}/simulator")
    print(f"  Baseline PDF Study UI    : http://localhost:{cfg.http_port}/baseline")
    print(f"  Printable QR Sheet       : http://localhost:{cfg.http_port}/qr-sheet")
    mode_tag = "EXTERNAL CLOUD BROKER" + (" + TLS" if cfg.mqtt_tls else "") if use_external_broker else "EMBEDDED AUTH+ACL+LWT"
    print(f"  MQTT 3.1.1 Broker        : {cfg.mqtt_host}:{cfg.mqtt_port} ({mode_tag})")
    if cfg.external_ws01:
        print("  WS-01 Mode               : WOKWI / EXTERNAL ESP32 (Python simulates WS-02, WS-03 & BLE)")
    print("  Remote Phone HTTPS Link  : Double-click share_https.bat in another terminal")
    print("=" * 72 + "\n", flush=True)

    # Auto-open browser on local desktop runs (skip in cloud/Docker where PORT is set or --no-browser is passed)
    open_paths = args.open
    if open_paths is None and not args.no_browser and not os.environ.get("PORT") and not os.environ.get("FIXPOINT_NO_BROWSER"):
        open_paths = "/hub"
    if open_paths and not args.no_browser and not os.environ.get("FIXPOINT_NO_BROWSER"):
        for raw_p in open_paths.split(","):
            p_clean = raw_p.strip()
            if p_clean:
                if not p_clean.startswith("/"):
                    p_clean = "/" + p_clean
                webbrowser.open(f"http://localhost:{cfg.http_port}{p_clean}")

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down FixPoint cleanly...")
    finally:
        httpd.shutdown()
        sim.stop()
        engine.stop()


if __name__ == "__main__":
    main()
