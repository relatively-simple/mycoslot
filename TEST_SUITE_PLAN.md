# Complete Test Suite Plan — MycoSlot Warehouse AI

## Goal Description
Establish an exhaustive, production-grade verification suite for **MycoSlot** that validates every subsystem end-to-end: SQLite persistence and WAL concurrency, messy spreadsheet ingestion and quarantine math, 1-sided/2-sided shelf geometry and dual-graph `A*` routing, LightGBM quantile calibration and cold-start `EWMA` fallback, read-only Gemini/RSS surroundings intelligence, 0-1 MILP slotting and cold-chain/cooler-door invariants, FastAPI contracts and security boundaries, multi-viewport Dark/Light UI layouts, live 2.5-second phone QR synchronization, and 100% offline resilience.

```mermaid
flowchart TD
    L1["Layer 1: SQLite Schema, Migrations & WAL Concurrency"] --> L2["Layer 2: CSV Hygiene, Quarantine & Entropy Drift"]
    L1 --> L3["Layer 3: 1-Sided/2-Sided Shelf Geometry & Dual-Graph A*"]
    L2 --> L5["Layer 5: 0-1 MILP Cost-Gate, Cold-Chain FEFO & Trip Scheduler"]
    L3 --> L5
    L4["Layer 4: 14d Weather, RSS News, LightGBM Quantiles, EWMA & Gemini Fallback"] --> L5
    L5 --> L6["Layer 6: FastAPI Contract, Security, Fuzzing & Latency SLAs"]
    L6 --> L7["Layer 7: Vite Build, Multi-Viewport Dark/Light UI & Live /browser E2E"]
    L7 --> L8["Layer 8: Air-Gapped Offline Resilience & Standalone Hygiene Audit"]
```

---

## Scope & Safeguards

- **Plan-Only Deliverable**: No application files or existing tests were altered in creating this plan.
- **Isolated Test Database Fixture**: All destructive, fuzzing, negative-stock, and multi-thread concurrency tests run against a temporary SQLite file (`tmp_path / "test_mycoslot.db"`) via `monkeypatch`, keeping the live demo database (`data/mycoslot.db`) untouched.

---

## Planned Test Modules by Layer

### 1. Shared Pytest Fixtures & Isolated SQLite Harness (`tests/conftest.py`)
- `isolated_db(tmp_path, monkeypatch)`: Redirects `backend.db.database.DB_PATH` to a temporary WAL-enabled SQLite database seeded with a deterministic 120-SKU fixture (plus an optional 4,000-SKU fixture for performance tests).
- `api_client(isolated_db)`: FastAPI `TestClient(app)` with clean state reset (`ACTIVE_HYGIENE_STATE`, `APPROVAL_LOG`, `_WX_API_CACHE`, `_RSS_CACHE`, `_AI_CACHE`).
- `mock_offline_network(monkeypatch)`: Forces `httpx.get` and `urllib.request.urlopen` to raise `TimeoutError` to verify 100% air-gapped operation.

---

### 2. Layer 1 — SQLite Persistence, Migrations & Concurrency (`tests/test_suite_sqlite_and_concurrency.py`)
- **Schema & Legacy Migration Idempotency**:
  - Build a pre-migration `warehouse_layouts` table lacking `shelf_meta_json` and `profile_json`, invoke `init_db()` twice, and assert clean `ALTER TABLE` upgrades and `recommendations` creation without data loss.
- **Grid Validation Boundaries**:
  - Assert `save_layout` rejects wrong row counts (`15×20`), ragged columns, empty grids, and invalid cell strings (`"LASER_WALL"`), while preserving `shelf_meta` and `profile` when omitted.
- **Manual Stock Table Upsert (`upsert_inventory_table_items`)**:
  - Submit multiple items with `sku_id=None`, blank/whitespace rows, mixed-case `temp_zone` (`"chilled"` vs `"ambient"`), and re-saves; assert unique deterministic `USR-{6-hex}` IDs and automatic `COLD_PERISHABLE` + 14-day expiry defaults for chilled items.
- **QR Scan Engine (`record_qr_scan`)**:
  - Test all QR formats: `"MYCO:LK-A-1000"`, shift-sheet pipe format `"SHIFT-01|SURGE-01|LK-A-1000"`, raw `"LK-A-1000"`, and surrounding whitespace.
  - Test `RECEIVE` (`+stock_qty`, `+scanned_in_today`, `base_daily_demand` unchanged) vs. `DISPATCH` (`stock_qty` clamped at `0` floor when `qty > stock_qty`, `+scanned_out_today`, `base_daily_demand` updated via `0.75 * old + 0.25 * (old + qty * 0.65)`).
- **Recommendations State Machine (`sync_recommendations`, `update_recommendation_status`)**:
  - Confirm `APPLIED` and `DISMISSED` items never revert to `PENDING` on subsequent sync passes, and applying a `LAYOUT_SHIFT` persists `zone = 'STATIC_FAST_A'` in `inventory_items`.
- **Multi-Thread WAL Concurrency Stress Test**:
  - Run 16 threads executing 40 simultaneous `record_qr_scan`, `get_recent_scans`, `upsert_inventory_table_items`, and `get_active_layout` calls; assert zero `OperationalError: database is locked` failures and exact stock totals.

---

### 3. Layer 2 — CSV Hygiene Gate, Quarantine & Location-Entropy Drift (`tests/test_hygiene.py`)
- **Header Alias Matrix**: Test all 15 `COLUMN_ALIASES` mappings (`product_id`, `description`, `dept`, `storage_temp`, `rack_bin`, `on_hand`, `best_before_days`, `barcode_ok`, `miss_rate`, `unit_cost`) with mixed casing, spaces, and UTF-8 BOM (`\ufeff`).
- **All 5 Hygiene & Quarantine Triggers**:
  1. `MISSING_DIMENSIONS`: Missing `bin_id` → `UNVERIFIED-BIN-{row}` + valid inferred `(x, y, aisle_id)` inside `100m × 80m`.
  2. `DUPLICATE_BIN`: Two SKUs claiming the same verified bin → second SKU quarantined (while multiple `UNVERIFIED-BIN-*` rows do not false-trigger duplicate bin).
  3. `NEGATIVE_OR_NULL_STOCK`: `-15` and `"N/A"` quantities → clamped to `0` and quarantined.
  4. `MISSING_SCAN` & `DRIFT_QUARANTINE`: Unverified scan status (`"0"`, `"false"`, `"missing"`, `"err"`, `""`) → `scan_error_rate >= 0.24` → quarantined with elevated `C_error`.
  5. `CHILLED` row missing `days_to_expiry` → increments `missing_expiry_count` cleanly.
- **Penalty & Drift Curves**:
  - Verify `compute_c_error` monotonicity and `$450` pallet value cap.
  - Verify `compute_ghost_inventory_drift` 30-shift trajectory (`> 99%` accuracy with QR check-in + 8-move cap vs. unverified drift).

---

### 4. Layer 3 — 1-Sided/2-Sided Shelf Geometry & Dual-Graph `A*` (`tests/test_suite_geometry_and_astar.py`)
- **Coordinate Round-Trips**: Verify `xy_to_rc(*rc_to_xy(r, c)) == (r, c)` across all `320` grid cells (`16 × 20`) plus out-of-bounds clamping.
- **Shelf Access Analyzer (`analyze_shelf_access`)**:
  - Verify `BLOCKED` (0 open faces), `ONE_SIDED` (1 open face), and `TWO_SIDED` (2+ open faces), plus `forklift_accessible` vs. `human_only_count` when bordering only `HUMAN_PATH`.
  - Verify `shelf_meta` overrides (`ONE_SIDED`, `TWO_SIDED`, `BLOCKED`, `open_sides: ["N"|"S"|"E"|"W"]`, `tier` validation).
- **Dual-Graph `A*` Safety & Directionality Invariants**:
  - **Forklift Graph (`find_forklift_path`)**: Every intermediate cell is strictly in `FORKLIFT_WALKABLE` (never `WALL`, `HUMAN_PATH`, `COLD_STORAGE`, `COOLER_DOOR`, or `SHELF`).
  - **Human Graph (`find_human_path`)**: Utilizes `HUMAN_PATH` shortcuts (`human_dist <= forklift_dist`) and detours around `busy_forklift_cells`.
  - **1-Sided Open-Face Approach**: Force shelf `(6, 10)` to `open_sides: ["E"]` when starting from West `(6, 2)` and assert `path_rcs[-2] == (6, 11)` (approaching strictly from the open East aisle).
  - **Disconnected Island Fallback**: Completely wall off a target shelf and assert termination in `< 5 ms` with fallback penalty distance (`+40m`).

---

### 5. Layer 4 — Weather Horizon, News RSS, LightGBM Quantiles, Cold-Start EWMA & Gemini LLM (`tests/test_suite_forecasting_and_agents.py`)
- **Forward-Horizon Persistence Gate (`colombo_live.py`)**:
  - Test exact regime transitions (`TRANSIENT_1DAY_RAIN`, `APPROACHING_WET_SEASON`, `COOL_DAMP_SLOWDOWN`, `SUSTAINED_MONSOON`, `SUSTAINED_HEAT`, `STEADY_NORMAL`), proving Day 0 rain does not pollute `Days +1..+13`.
  - Test all 5 Sri Lankan locations, manual overrides (`rain_override_mm`, `temp_override_c`), and 5-minute `_WX_API_CACHE` TTL.
- **News RSS Classifier (`news_rss_agent.py`)**:
  - Test `classify_news_headline` across all 5 operational signal categories (`SUPPLY_PORT_DELAY` `+2d` buffer, `HEALTH_DENGUE_ALERT`, `FESTIVAL_POYA_CALENDAR`, `MONSOON_SEASON_ONSET` 7d vs 2d, `RETAIL_PROMO_SURGE`), irrelevant headline rejection (`None`), and malformed XML fallback.
- **Read-Only Shock Parser (`shock_agent.py`)**:
  - Test `OFFICIAL_WARNING`, `LOCAL_NEWS`, and `RUMOR_LOW_CONF` confidence calibration (`p_i`) and confirm `ShockAlertJSON` carries zero bin/rack commands.
- **LightGBM Quantiles & Anti-Leakage (`forecaster.py`)**:
  - Verify strict chronological train/val/test date ordering (`max(train) < min(val) < min(test)`).
  - Fuzz `predict_live_family_forecasts` across 25 extreme weather/promo/shock combinations and assert `0 <= q20 <= q50 <= q85` across all 10 families, sunny-weather `RAIN_GEAR` downturn (`surge_ratio < 0.70`), and transient 1-day rain suppression (`relocation_eligible == False`).
- **Cold-Start EWMA (`forecast_cold_start_sku`)**:
  - Verify `alpha = 0.35` smoothing with live `scanned_out_today` spikes and seasonal multipliers (`0.48x` dry sun, `1.45x` wet season, `1.32x` heatwave hydration).
- **Hybrid Gemini Agent (`llm_surroundings_agent.py`)**:
  - Test mocked Gemini 2.0 Flash JSON refinement, multiplier clamping (`[0.30, 2.20]`), 5-min MD5 cache, and automatic fallback on malformed JSON or HTTP errors.

---

### 6. Layer 5 — 0-1 MILP Cost-Gate, Perishable FEFO & Dual-Command Trip Scheduler (`tests/test_suite_solvers_and_schedules.py`)
- **MILP Cost-Gate (`metabolic_milp.py`)**:
  - Verify `0` `CHILLED` SKUs ever enter ambient surge (`BLOCKED_COLD_CHAIN`), quarantined SKUs are blocked from Tier-2 pulls, `active_moves_count <= max_moves_per_shift`, `projected_surge_occupancy <= surge_capacity_bays`, stalled bay eviction (`stalled=True`), same-aisle congestion penalty, and `< 50 ms` solve time on 80 candidates.
- **Perishable FEFO & Supplier POs (`perishable_fefo.py`)**:
  - Verify `CRITICAL` (`<= 4d`) vs `HIGH` (`<= 6d`) expiry rescue alerts, internal `COLD-FRONT-AIRLOCK` staging for surging chilled items, and `supplier_po_alerts` shortfall math (`+2d` port delay buffer).
- **Trip & Cooler Optimizer (`trip_optimizer.py`)**:
  - Verify Dual-Command Forklift Loops (`optimized_forklift_m <= unoptimized_forklift_m`), **zero simultaneous aisle conflicts** (`aisle_conflicts == 0`, `aisle_wait_minutes == 0.0`), and consolidated Cooler-Door batches (`3`–`4` batches routed strictly through `COOLER_DOOR` with non-overlapping labels).

---

### 7. Layer 6 — FastAPI Contract, Validation, Security & Latency SLAs (`tests/test_api_and_model_quality.py`)
- **Complete Route Matrix**: Exercise all 21 API & SPA routes (`GET`/`POST`), including `/api/nonexistent` → `404`.
- **Security & Fuzzing**:
  - Path traversal check on `/api/load-sample-csv/..%2F..%2Frun.py` → `404`.
  - Out-of-bounds Pydantic payloads (`rain_override_mm`, `temp_override_c`, `qty`, `max_rearrangements`) → `422`.
  - Gemini API key non-disclosure across all GET/POST responses.
  - `Cache-Control: no-store` header verification on `/` and `/scan`.
- **Warm Latency SLAs**: `/api/plan < 500 ms`, `/api/qr/scan < 80 ms`, `/api/layout/analyze < 60 ms`.

---

### 8. Layer 7 — Frontend Build, Live `/browser` E2E, Responsive & Visual Matrix (`tests/verify_full_browser_checklist.md`)
1. **Build & Bundle Budget**: `npm run build` exits `0` (`0` TS errors, `0` Vite warnings, `index-*.js < 150 kB`, `vendor-qr-*.js` lazy-loaded exclusively on `/scan`).
2. **5-Slide Setup Wizard**:
   - Flush `top: 0` viewport alignment; Slide 1 profile & optional key; Slide 2 Demo / CSV Upload / Manual Table Add+Delete+Save (`+N` `USR-*` items); Slide 3 templates + Blank Floor invalid-layout guard + drag painting; Slide 4 `1-Sided` / `2-Sided` / `N,S,E,W` / rack-tier inspector & blocked-shelf warning; Slide 5 launch.
3. **4-Page Workspace & Live 2.5s QR Polling Sync**:
   - **Floor Map**: `0` default route polylines, single-click `A*` trace & clear, 1-sided/2-sided shelf edge bars, `Approve Shift`, `@media print` `.no-print` hiding.
   - **Stock & Buying**: Fire background `POST /api/qr/scan` while page is open → verify automatic UI update within `3.5s` without reload; verify amber **EWMA Warning Banner** & `EWMA` badge, `Increase Stock Order` vs `Reduce Intake` cards, `LKR`/`USD` currency toggle, and `Phone Scanner & QRs` modal SVGs.
   - **Trips & Cooler**: Trace `COLD-BATCH-1`, `FL-01`, and `PK-01` with clean non-overlapping labels.
   - **Weather & News**: Test all 5 horizon profiles, RSS checkboxes, `Refresh`, operational note, `Poya / Promo`, `Cap` slider, and `Re-Run`.
4. **Notification Bell Drawer & Edit Layout**:
   - Verify badge count, `Apply` (`LAYOUT_SHIFT` persistence) and `Dismiss` persistence across page reload, and `Edit Layout` jump to Slide 3 with working Close (`X`).
5. **5-Viewport × Dark/Light Zero-Overflow Matrix**:
   - Verify `document.documentElement.scrollWidth <= window.innerWidth`, readable contrast, `0` console/page errors, and `0` HTTP `>= 400` responses at `1920×1080`, `1440×900`, `1024×768`, `390×844` (`/` and `/scan`), and `360×740` (`/scan`).

---

### 9. Layer 8 — Air-Gapped Offline Resilience & Standalone Hygiene Audit (`tests/test_suite_offline_and_branding.py`)
- **100% Air-Gapped Lifecycle**: Disable all external HTTP sockets and run setup → stock upsert → plan → QR scan → recommendation apply (`HTTP 200`, `< 350 ms`).
- **Standalone Branding Audit**: Automated scan across active `backend/`, `frontend/src/`, `frontend/index.html`, and rendered SPA HTML confirming `0` occurrences of team names, competition branding, `"Manhattan"`, or legacy baseline labels (`"Static Legacy"`, `"Naive AI"`, `"Reckless"`).

---

## Execution Commands (When Ready to Run)

```powershell
# 1. Frontend TypeScript & Production Chunk Budget Check
Push-Location frontend; npm run build; Pop-Location

# 2. Complete Multi-Layer Pytest Suite
.\.venv\Scripts\python.exe -m pytest tests/ -v --durations=10

# 3. End-to-End Smoke Verifier
.\.venv\Scripts\python.exe scripts/verify_e2e.py
```
