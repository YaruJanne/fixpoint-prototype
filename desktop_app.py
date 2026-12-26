"""
FixPoint Standalone Desktop Application (Windows GUI Launcher)
Can be run directly (`python desktop_app.py`) or compiled into a single
portable executable (`FixPoint.exe`) via PyInstaller — zero Python setup
required on target desktops!

AI assistance acknowledged per MITM 5423 Assignment 2 Section 7.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from dataclasses import replace
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, scrolledtext

_REPO_ROOT = Path(__file__).resolve().parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from edge.config import FixPointConfig, load_config
from edge.context_engine import FixPointContextEngine
from edge.mqtt_broker import EmbeddedMQTTBroker
from edge.paths import BUNDLE_DIR, DATA_DIR, MEDIA_DIR
from edge.web_server import FixPointHTTPServer, get_lan_ip
from media.generate_media import generate_all
from simulator.workstation_sim import FactorySimulator


def _find_free_port(preferred: list[int], host: str = "127.0.0.1") -> int:
    for port in preferred:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return int(s.getsockname()[1])


def _run_broker_loop(broker: EmbeddedMQTTBroker, ready_evt: threading.Event, stop_evt: threading.Event) -> None:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    async def runner():
        await broker.start()
        ready_evt.set()
        while not stop_evt.is_set():
            await asyncio.sleep(0.25)
        await broker.stop()

    try:
        loop.run_until_complete(runner())
    except Exception:
        pass
    finally:
        loop.close()


class _TkLogHandler(logging.Handler):
    def __init__(self, callback):
        super().__init__()
        self._cb = callback

    def emit(self, record):
        try:
            msg = self.format(record)
            self._cb(msg)
        except Exception:
            pass


class FixPointDesktopApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("FixPoint — Offline Maintenance Instruction Server")
        self.root.geometry("660x580")
        self.root.minsize(600, 520)
        self.root.configure(bg="#f1f5f9")
        try:
            ico = BUNDLE_DIR / "assets" / "fixpoint.ico"
            if ico.exists():
                self.root.iconbitmap(str(ico))
        except Exception:
            pass

        self.broker: EmbeddedMQTTBroker | None = None
        self.engine: FixPointContextEngine | None = None
        self.sim: FactorySimulator | None = None
        self.httpd: FixPointHTTPServer | None = None
        self.broker_stop = threading.Event()
        self.tunnel_proc: subprocess.Popen | None = None
        self.public_url: str | None = None

        self.http_port = 8000
        self.mqtt_port = 1883
        self.lan_ip = get_lan_ip()

        self._build_ui()
        self._setup_logging()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        threading.Thread(target=self._start_backend, daemon=True).start()

    def _build_ui(self) -> None:
        # Dark Navy Header
        hdr = tk.Frame(self.root, bg="#0f172a", padx=18, pady=14)
        hdr.pack(fill="x")
        tk.Label(
            hdr,
            text="FP  FixPoint Desktop Edition",
            font=("Segoe UI", 15, "bold"),
            fg="#ffffff",
            bg="#0f172a",
        ).pack(anchor="w")
        tk.Label(
            hdr,
            text="Context-Aware Offline Maintenance Instruction Delivery (MITM 5423 — UTeM)",
            font=("Segoe UI", 9),
            fg="#94a3b8",
            bg="#0f172a",
        ).pack(anchor="w", pady=(2, 0))

        # Status Card
        body = tk.Frame(self.root, bg="#f1f5f9", padx=16, pady=12)
        body.pack(fill="both", expand=True)

        status_card = tk.Frame(body, bg="#ffffff", bd=1, relief="solid", padx=14, pady=10)
        status_card.pack(fill="x", pady=(0, 10))

        self.lbl_status = tk.Label(
            status_card,
            text="⏳ Starting FixPoint Edge Server & MQTT Broker...",
            font=("Segoe UI", 11, "bold"),
            fg="#b45309",
            bg="#ffffff",
        )
        self.lbl_status.pack(anchor="w")

        self.lbl_urls = tk.Label(
            status_card,
            text="Preparing local web server and virtual workstations...",
            font=("Consolas", 9),
            fg="#334155",
            bg="#ffffff",
            justify="left",
        )
        self.lbl_urls.pack(anchor="w", pady=(4, 0))

        self.lbl_public = tk.Label(
            status_card,
            text="",
            font=("Consolas", 9, "bold"),
            fg="#15803d",
            bg="#ffffff",
        )
        self.lbl_public.pack(anchor="w", pady=(2, 0))

        # 6 Launch Buttons (2 rows x 3 cols)
        tk.Label(
            body,
            text="Open FixPoint Modules in Your Browser:",
            font=("Segoe UI", 10, "bold"),
            fg="#0f172a",
            bg="#f1f5f9",
        ).pack(anchor="w", pady=(0, 6))

        grid = tk.Frame(body, bg="#f1f5f9")
        grid.pack(fill="x", pady=(0, 10))
        for c in range(3):
            grid.columnconfigure(c, weight=1, uniform="col")

        buttons = [
            ("Home Hub (Start Here)", "/hub", "#1d4ed8"),
            ("3D Factory Twin", "/3d", "#7e22ce"),
            ("Technician Phone App", "/", "#15803d"),
            ("Simulator Control", "/simulator", "#0369a1"),
            ("Baseline PDF Study", "/baseline", "#475569"),
            ("Printable QR Sheet", "/qr-sheet", "#334155"),
        ]
        self.nav_buttons: list[tk.Button] = []
        for idx, (label, path, color) in enumerate(buttons):
            r, c = divmod(idx, 3)
            btn = tk.Button(
                grid,
                text=label,
                font=("Segoe UI", 9, "bold"),
                fg="#ffffff",
                bg=color,
                activebackground="#0f172a",
                activeforeground="#ffffff",
                relief="flat",
                cursor="hand2",
                pady=10,
                state="disabled",
                command=lambda p=path: self._open_path(p),
            )
            btn.grid(row=r, column=c, sticky="nsew", padx=4, pady=4)
            self.nav_buttons.append(btn)

        # Share & Quick Demo Row
        act = tk.Frame(body, bg="#f1f5f9")
        act.pack(fill="x", pady=(0, 10))

        self.btn_copy = tk.Button(
            act,
            text="Copy Wi-Fi Share Link",
            font=("Segoe UI", 9, "bold"),
            bg="#e2e8f0",
            fg="#0f172a",
            relief="flat",
            cursor="hand2",
            padx=10,
            pady=7,
            state="disabled",
            command=self._copy_lan_link,
        )
        self.btn_copy.pack(side="left", padx=(0, 6))

        self.btn_tunnel = tk.Button(
            act,
            text="Share Public HTTPS Link",
            font=("Segoe UI", 9, "bold"),
            bg="#0f766e",
            fg="#ffffff",
            relief="flat",
            cursor="hand2",
            padx=10,
            pady=7,
            state="disabled",
            command=self._toggle_public_tunnel,
        )
        self.btn_tunnel.pack(side="left", padx=(0, 6))

        self.btn_fault = tk.Button(
            act,
            text="Demo: Fault E-217",
            font=("Segoe UI", 9, "bold"),
            bg="#b91c1c",
            fg="#ffffff",
            relief="flat",
            cursor="hand2",
            padx=10,
            pady=7,
            state="disabled",
            command=self._trigger_demo_fault,
        )
        self.btn_fault.pack(side="left", padx=(0, 6))

        self.btn_reset = tk.Button(
            act,
            text="Reset All Normal",
            font=("Segoe UI", 9, "bold"),
            bg="#15803d",
            fg="#ffffff",
            relief="flat",
            cursor="hand2",
            padx=10,
            pady=7,
            state="disabled",
            command=self._reset_all,
        )
        self.btn_reset.pack(side="left")

        # Live Activity Log
        tk.Label(
            body,
            text="Live Edge Server Activity Log (keep this window open while using FixPoint):",
            font=("Segoe UI", 9, "bold"),
            fg="#334155",
            bg="#f1f5f9",
        ).pack(anchor="w", pady=(0, 4))

        self.log_box = scrolledtext.ScrolledText(
            body,
            height=9,
            font=("Consolas", 9),
            bg="#0f172a",
            fg="#e2e8f0",
            insertbackground="#ffffff",
            relief="flat",
            state="disabled",
        )
        self.log_box.pack(fill="both", expand=True)

        # Footer
        ftr = tk.Frame(self.root, bg="#e2e8f0", padx=16, pady=6)
        ftr.pack(fill="x")
        tk.Label(
            ftr,
            text=f"Data folder: {DATA_DIR}",
            font=("Segoe UI", 8),
            fg="#475569",
            bg="#e2e8f0",
        ).pack(side="left")
        tk.Button(
            ftr,
            text="Quit Server",
            font=("Segoe UI", 9, "bold"),
            bg="#dc2626",
            fg="#ffffff",
            relief="flat",
            cursor="hand2",
            padx=12,
            pady=3,
            command=self.on_close,
        ).pack(side="right")

    def _setup_logging(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", "%H:%M:%S")
        root_log = logging.getLogger()
        root_log.setLevel(logging.INFO)
        handler = _TkLogHandler(self._append_log_threadsafe)
        handler.setFormatter(fmt)
        root_log.addHandler(handler)
        try:
            fh = logging.FileHandler(DATA_DIR / "fixpoint_desktop.log", encoding="utf-8")
            fh.setFormatter(fmt)
            root_log.addHandler(fh)
        except Exception:
            pass

    def _append_log_threadsafe(self, text: str) -> None:
        def _do():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", text + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        try:
            self.root.after(0, _do)
        except Exception:
            pass

    def _start_backend(self) -> None:
        try:
            base_cfg = load_config()
            self.http_port = _find_free_port([base_cfg.http_port, 8000, 8080, 8088, 8888], "0.0.0.0")
            use_external_broker = base_cfg.mqtt_host not in ("127.0.0.1", "localhost", "0.0.0.0")
            self.mqtt_port = base_cfg.mqtt_port if use_external_broker else _find_free_port([base_cfg.mqtt_port, 1883, 1884, 1885], "127.0.0.1")
            cfg: FixPointConfig = replace(base_cfg, http_port=self.http_port, mqtt_port=self.mqtt_port)

            generate_all()

            if not use_external_broker:
                users = {cfg.mqtt_edge_user: cfg.mqtt_edge_pass, cfg.mqtt_sim_user: cfg.mqtt_sim_pass}
                acls = {
                    cfg.mqtt_edge_user: {"pub": ["fixpoint/#"], "sub": ["fixpoint/#"]},
                    cfg.mqtt_sim_user: {"pub": ["fixpoint/line1/#"], "sub": ["fixpoint/line1/#"]},
                }
                self.broker = EmbeddedMQTTBroker(cfg.mqtt_host, cfg.mqtt_port, users=users, acls=acls)
                ready = threading.Event()
                threading.Thread(
                    target=_run_broker_loop,
                    args=(self.broker, ready, self.broker_stop),
                    daemon=True,
                ).start()
                ready.wait(timeout=5.0)
            else:
                self._append_log_threadsafe(f"Connecting to external MQTT broker {cfg.mqtt_host}:{cfg.mqtt_port} (TLS={cfg.mqtt_tls})...")

            self.engine = FixPointContextEngine(cfg, MEDIA_DIR)
            self.engine.start()
            time.sleep(0.25)

            self.sim = FactorySimulator(cfg)
            self.sim.start()
            time.sleep(0.25)

            self.httpd = FixPointHTTPServer((cfg.http_host, cfg.http_port), cfg, self.engine, self.broker, self.sim)
            threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

            self.root.after(0, self._on_backend_ready)
        except Exception as exc:
            self._append_log_threadsafe(f"STARTUP ERROR: {exc}")
            self.root.after(0, lambda: messagebox.showerror("FixPoint Startup Error", str(exc)))

    def _on_backend_ready(self) -> None:
        self.lbl_status.configure(text=f"● FixPoint Server Online (HTTP :{self.http_port}  |  MQTT :{self.mqtt_port})", fg="#15803d")
        self.lbl_urls.configure(
            text=f"This PC   : http://localhost:{self.http_port}/hub\n"
                 f"Same Wi-Fi: http://{self.lan_ip}:{self.http_port}/hub"
        )
        for btn in self.nav_buttons:
            btn.configure(state="normal")
        for b in (self.btn_copy, self.btn_tunnel, self.btn_fault, self.btn_reset):
            b.configure(state="normal")
        self._append_log_threadsafe(f"Ready! Opening http://localhost:{self.http_port}/hub in your browser...")
        if not os.environ.get("FIXPOINT_NO_BROWSER"):
            self._open_path("/hub")

    def _open_path(self, path: str) -> None:
        webbrowser.open(f"http://localhost:{self.http_port}{path}")

    def _copy_lan_link(self) -> None:
        url = self.public_url or f"http://{self.lan_ip}:{self.http_port}/hub"
        self.root.clipboard_clear()
        self.root.clipboard_append(url)
        self.btn_copy.configure(text="Copied Link!")
        self.root.after(1800, lambda: self.btn_copy.configure(text="Copy Wi-Fi Share Link"))

    def _trigger_demo_fault(self) -> None:
        if self.sim:
            self.sim.trigger_fault("WS-01", "E-217")
            self.sim.walk_to_station("WS-01", reports=3)
            self._append_log_threadsafe("Demo Triggered: WS-01 FAULT E-217 + Technician walked to WS-01.")

    def _reset_all(self) -> None:
        if self.sim and self.engine:
            self.engine.set_edge_reachable(True)
            self.engine.set_tamper_clip(None)
            self.sim.revive_workstation("WS-01")
            for ws in ("WS-01", "WS-02", "WS-03"):
                self.sim.clear_fault(ws)
            self.engine.update_noise(62.0, manual_override=None)
            self._append_log_threadsafe("All workstations, Wi-Fi, tamper, and noise reset to Normal.")

    def _toggle_public_tunnel(self) -> None:
        if self.tunnel_proc and self.tunnel_proc.poll() is None:
            self.tunnel_proc.terminate()
            self.tunnel_proc = None
            self.public_url = None
            self.lbl_public.configure(text="")
            self.btn_tunnel.configure(text="Share Public HTTPS Link", bg="#0f766e")
            self._append_log_threadsafe("Public HTTPS tunnel stopped.")
            return

        cloudflared = shutil.which("cloudflared")
        ssh_bin = shutil.which("ssh")
        if cloudflared:
            cmd = [cloudflared, "tunnel", "--url", f"http://localhost:{self.http_port}"]
            pattern = re.compile(r"https://[a-zA-Z0-9.-]+\.trycloudflare\.com")
        elif ssh_bin:
            cmd = [
                ssh_bin, "-o", "StrictHostKeyChecking=no", "-o", "ServerAliveInterval=30",
                "-R", f"80:localhost:{self.http_port}", "nokey@localhost.run",
            ]
            pattern = re.compile(r"https://[a-zA-Z0-9.-]+\.(?:lhr\.life|localhost\.run)")
        else:
            messagebox.showinfo(
                "Tunnel Tool Not Found",
                "Neither cloudflared nor OpenSSH (ssh) was found on this PC.\n"
                "You can still share the Wi-Fi link on the same network, or deploy to Render/Cloud for a permanent HTTPS link.",
            )
            return

        self.btn_tunnel.configure(text="Connecting Tunnel...", bg="#b45309")
        self._append_log_threadsafe("Starting public HTTPS tunnel (gives real camera/mic access on remote phones)...")

        def _watch():
            try:
                creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=creationflags,
                )
                self.tunnel_proc = proc
                assert proc.stdout is not None
                for line in proc.stdout:
                    m = pattern.search(line)
                    if m:
                        url = m.group(0) + "/hub"
                        self.public_url = url
                        self.root.after(0, lambda u=url: self._on_tunnel_ready(u))
            except Exception as exc:
                self._append_log_threadsafe(f"Tunnel error: {exc}")

        threading.Thread(target=_watch, daemon=True).start()

    def _on_tunnel_ready(self, url: str) -> None:
        self.lbl_public.configure(text=f"Public HTTPS: {url}  (Click 'Copy Wi-Fi Share Link' to copy!)")
        self.btn_tunnel.configure(text="Stop Public Tunnel", bg="#b91c1c")
        self.root.clipboard_clear()
        self.root.clipboard_append(url)
        self._append_log_threadsafe(f"Public HTTPS ready & copied to clipboard: {url}")

    def on_close(self) -> None:
        try:
            if self.tunnel_proc and self.tunnel_proc.poll() is None:
                self.tunnel_proc.terminate()
            if self.httpd:
                self.httpd.shutdown()
            if self.sim:
                self.sim.stop()
            if self.engine:
                self.engine.stop()
            self.broker_stop.set()
        except Exception:
            pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    if "--headless" in sys.argv:
        from run_fixpoint import main as _run_cli
        sys.argv = [a for a in sys.argv if a != "--headless"]
        _run_cli()
    else:
        FixPointDesktopApp().run()
