# MycoSlot — AI Warehouse Layout, Live QR Stocking & Path Optimizer

**MycoSlot** is a standalone warehouse intelligence platform that models your physical floor grid (1-sided/2-sided shelves, wide forklift lanes, narrow human shortcuts, and cooler doors), syncs live phone QR scans into SQLite, predicts bidirectional weather & local news demand shifts, and optimizes front-bay arrangements and conflict-free floor routes.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/relatively-simple/mycoslot)

---

## Core Capabilities

1. **5-Slide Interactive Setup Wizard & Custom Floor Modeling**
   - **Your Warehouse** → **Your Stock** (demo stock, CSV upload, or direct table entry) → **Floor Map** (starter templates or paintable 20×16 grid) → **Shelf Access** (1-sided vs. 2-sided picking faces, blocked-shelf detection, and heavy/light rack levels) → **Ready to Arrange**.
   - Includes a one-click **Reset Setup** option in the sidebar to restart from Slide 1 cleanly before demos.
2. **Hybrid Demand & Surroundings AI**
   - **LightGBM Quantiles (`Q20 / Q50 / Q85`)** with chronological validation tuning and conformal scaling for established SKUs.
   - **Algorithmic Exponential Smoothing (`EWMA`)** automatic cold-start fallback for newly added custom items (with explicit UI notice).
   - **Read-Only Gemini 2.0 Flash + Live Sri Lankan News RSS & 14-Day Open-Meteo Weather** (with automatic offline fallback) handling both seasonal order surges and intake cuts (such as reducing umbrella intake ahead of sustained sunny weather).
3. **0-1 MILP Cost-Gate, Dual-Graph `A*` Routing & Cooler Batching**
   - Keeps **94% of core racks fixed** while staging high-ROI movers onto accessible front Surge Shelves (`scipy.optimize.milp`), enforcing strict cold-chain isolation.
   - Routes forklifts along wide lanes (`Dual-Command Loops`) and human pickers through narrow shortcuts (`0` aisle conflicts), consolidating chilled picks into `3–4` sealed cooler-door batches per shift.
4. **Live Phone QR Scanner (`/scan`) & Real-Time Stock Sync**
   - Rear-camera QR scanning (`RECEIVE +Stock` / `DISPATCH -Stock`) writes directly to SQLite (WAL mode) and auto-updates desktop stock balances, ABC fast-sellers, expected stock to buy, and Bell recommendation alerts every 2.5 seconds.
   - *Note:* Live mobile rear-camera access on `/scan` requires HTTPS (provided automatically when deployed via Render / Railway / HTTPS proxy).

---

## Quickstart

### Local Python + Web Interface
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
cd frontend && npm ci && npm run build && cd ..
.\.venv\Scripts\python.exe run.py --open
```
Open **`http://127.0.0.1:8000`** in your browser.

### Docker
```bash
docker compose up --build
```

---

## Automated Verification
```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -v
.\.venv\Scripts\python.exe scripts/verify_e2e.py
```
