"""
FixPoint Portable Path Resolver
Works seamlessly across:
  1. Standard Python source checkout (python run_fixpoint.py)
  2. Standalone PyInstaller frozen executable (FixPoint.exe)
  3. Cloud / Docker deployments (Render, Railway, Fly.io, Cloud Run)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


# Read-only bundled assets (pwa/, .env.example, etc.)
if is_frozen():
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS")).resolve()
else:
    BUNDLE_DIR = Path(__file__).resolve().parent.parent


# Writable runtime directory (media/, fixpoint_audit.db, optional .env)
_env_data_dir = os.environ.get("FIXPOINT_DATA_DIR")
if _env_data_dir:
    DATA_DIR = Path(_env_data_dir).expanduser().resolve()
elif is_frozen():
    _base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    DATA_DIR = (Path(_base) / "FixPoint").resolve()
else:
    DATA_DIR = BUNDLE_DIR


PWA_DIR = BUNDLE_DIR / "pwa"
MEDIA_DIR = DATA_DIR / "media"
DB_PATH = DATA_DIR / "edge" / "fixpoint_audit.db"
