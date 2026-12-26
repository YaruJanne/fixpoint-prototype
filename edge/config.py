"""
FixPoint Configuration Loader
Reads environment variables and optional local .env file without hard-coding secrets.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from edge.paths import BUNDLE_DIR, DATA_DIR

ROOT_DIR = BUNDLE_DIR


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        os.environ.setdefault(key, val)


@dataclass(frozen=True)
class FixPointConfig:
    http_host: str
    http_port: int
    mqtt_host: str
    mqtt_port: int
    mqtt_tls: bool
    external_ws01: bool
    mqtt_edge_user: str
    mqtt_edge_pass: str
    mqtt_sim_user: str
    mqtt_sim_pass: str
    ble_hysteresis_db: float
    ble_consecutive: int
    ble_ambiguity_db: float
    qr_ttl_sec: int
    fault_stale_sec: int
    cache_max_days: int
    noise_high_dba: float
    noise_high_sec: int
    noise_low_dba: float
    noise_low_sec: int
    using_default_creds: bool


def load_config() -> FixPointConfig:
    env_file = DATA_DIR / ".env"
    if not env_file.exists():
        env_file = Path.cwd() / ".env"
    _load_dotenv(env_file)
    example_file = BUNDLE_DIR / ".env.example"
    using_defaults = not env_file.exists()
    if using_defaults:
        _load_dotenv(example_file)

    # Support cloud platform PORT env var (Render, Railway, Cloud Run, Fly.io)
    http_port_raw = os.environ.get("PORT") or os.environ.get("FIXPOINT_HTTP_PORT") or "8000"
    mqtt_tls = os.environ.get("FIXPOINT_MQTT_TLS", "false").strip().lower() in ("1", "true", "yes", "on")
    external_ws01 = os.environ.get("FIXPOINT_EXTERNAL_WS01", "false").strip().lower() in ("1", "true", "yes", "on")

    return FixPointConfig(
        http_host=os.environ.get("FIXPOINT_HOST", "0.0.0.0"),
        http_port=int(http_port_raw),
        mqtt_host=os.environ.get("FIXPOINT_MQTT_HOST", "127.0.0.1"),
        mqtt_port=int(os.environ.get("FIXPOINT_MQTT_PORT", "8883" if mqtt_tls else "1883")),
        mqtt_tls=mqtt_tls,
        external_ws01=external_ws01,
        mqtt_edge_user=os.environ.get("FIXPOINT_MQTT_USER", "fixpoint_edge"),
        mqtt_edge_pass=os.environ.get("FIXPOINT_MQTT_PASS", "change_me_local_dev"),
        mqtt_sim_user=os.environ.get("FIXPOINT_SIM_USER", "fixpoint_ws"),
        mqtt_sim_pass=os.environ.get("FIXPOINT_SIM_PASS", "change_me_ws_dev"),
        ble_hysteresis_db=float(os.environ.get("FIXPOINT_BLE_HYSTERESIS_DB", "6.0")),
        ble_consecutive=int(os.environ.get("FIXPOINT_BLE_CONSECUTIVE", "3")),
        ble_ambiguity_db=float(os.environ.get("FIXPOINT_BLE_AMBIGUITY_DB", "3.0")),
        qr_ttl_sec=int(os.environ.get("FIXPOINT_QR_TTL_SEC", "120")),
        fault_stale_sec=int(os.environ.get("FIXPOINT_FAULT_STALE_SEC", "15")),
        cache_max_days=int(os.environ.get("FIXPOINT_CACHE_MAX_DAYS", "7")),
        noise_high_dba=float(os.environ.get("FIXPOINT_NOISE_HIGH_DBA", "80.0")),
        noise_high_sec=int(os.environ.get("FIXPOINT_NOISE_HIGH_SEC", "5")),
        noise_low_dba=float(os.environ.get("FIXPOINT_NOISE_LOW_DBA", "70.0")),
        noise_low_sec=int(os.environ.get("FIXPOINT_NOISE_LOW_SEC", "10")),
        using_default_creds=using_defaults,
    )
