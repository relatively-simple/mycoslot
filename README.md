---
title: MycoSlot Warehouse AI
emoji: 📦
colorFrom: green
colorTo: blue
sdk: docker
app_port: 7860
---

# MycoSlot — AI Warehouse Layout, Live QR Stocking & Path Optimizer

**MycoSlot** is a standalone warehouse intelligence platform that models your physical floor grid (1-sided/2-sided shelves, wide forklift lanes, narrow human shortcuts, and cooler doors), syncs live phone QR scans into SQLite, predicts bidirectional weather & local news demand shifts across 20 warehouse categories, analyzes 365-day annual stock flows into exact box-level purchase orders, and optimizes front-bay arrangements and conflict-free floor routes.

---

## Live Web Deployment

- **Production HTTPS URL (FastAPI Cloud Free Tier):** `https://nexus-61613aff.fastapicloud.dev`
- **Automated CI/CD:** `.github/workflows/deploy.yml` runs `python -m pytest tests/ -q` before pushing updates live on every commit to `main`.
- **Optional Security Environment Variables:** `MYCOSLOT_ADMIN_TOKEN` (protects mutating admin routes via `X-Admin-Token` when set), `MYCOSLOT_CORS_ORIGINS` (restricts allowed CORS origins), `MYCOSLOT_DB_PATH` (explicit SQLite path), and `GEMINI_MODEL` (defaults to `gemini-2.5-flash`).

---

## Core Capabilities

1. **5-Slide Interactive Setup Wizard & Custom Floor Modeling**
   - **Your Warehouse** → **Your Stock** (demo stock, CSV upload, or direct table entry) → **Floor Map** (starter templates or paintable 20×16 grid) → **Shelf Access** (1-sided vs. 2-sided picking faces, blocked-shelf detection, and heavy/light rack levels) → **Ready to Arrange**.
   - Includes a one-click **Reset Setup** option in the sidebar to restart from Slide 1 cleanly before demos.
2. **Hybrid Demand & Surroundings AI**
   - **LightGBM Quantiles (`Q20 / Q50 / Q85`)** trained across 20 Sri Lankan FMCG & seasonal categories (on a calibrated synthetic annual benchmark dataset when proprietary WMS history isn't loaded), fed with live SQLite / uploaded Flow CSV category lags and conformal scaling.
   - **Single-Period Exponential Blend (`alpha = 0.35`)** automatic cold-start fallback for newly added custom items without ML history (with explicit UI notice).
   - **Read-Only Gemini 2.5 Flash (configurable via `GEMINI_MODEL`) + Live Sri Lankan News RSS & 14-Day Open-Meteo Weather** (with automatic statistical fallback and prompt-injection delimiters) handling both seasonal order surges and intake cuts (such as reducing umbrella intake ahead of sustained sunny weather).
3. **0-1 MILP Cost-Gate, Dual-Graph `A*` Routing & Cooler Batching**
   - Preserves most core back racks statically while staging high-ROI movers onto accessible front Surge Shelves (`scipy.optimize.milp` with configurable labor, move, and net-ROI `tau` thresholds + currency toggle `1 USD = 300 LKR`), enforcing strict cold-chain isolation.
   - Routes forklifts along wide lanes (`Dual-Command Loops`) and human pickers through narrow shortcuts across duration-aware staggered windows, consolidating chilled picks into `1–4` sealed cooler-door batches scaled to actual chilled workload.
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
