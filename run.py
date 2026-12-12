"""Single-command launcher for the MycoSlot AI Warehouse Optimizer."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import webbrowser
import uvicorn


ROOT_DIR = Path(__file__).resolve().parent


def ensure_data_ready() -> None:
    catalog = ROOT_DIR / "data" / "processed" / "sku_catalog.parquet"
    model = ROOT_DIR / "data" / "processed" / "models" / "lgb_q50.joblib"
    if not catalog.exists() or not model.exists():
        print("[MycoSlot] Initializing warehouse catalog & LightGBM forecasting models...")
        subprocess.run([sys.executable, str(ROOT_DIR / "scripts" / "build_dataset.py")], check=True)


def main() -> None:
    default_host = os.getenv("HOST", "127.0.0.1")
    default_port = int(os.getenv("PORT", "8000"))

    parser = argparse.ArgumentParser(description="Launch MycoSlot AI Warehouse Optimizer")
    parser.add_argument("--host", default=default_host, help="Bind host (default 127.0.0.1 or $HOST)")
    parser.add_argument("--port", type=int, default=default_port, help="Bind port (default 8000 or $PORT)")
    parser.add_argument("--open", action="store_true", help="Open browser automatically")
    args = parser.parse_args()

    ensure_data_ready()
    url = f"http://{args.host}:{args.port}"
    print(f"[MycoSlot] Running AI Warehouse Layout & Trip Optimizer at {url}")
    if args.open:
        webbrowser.open(url)

    uvicorn.run("backend.api.main:app", host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
