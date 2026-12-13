"""SQLite Persistence Layer for Custom Warehouse Layouts, Live Stock & QR Scans.

Manages:
1. User-painted 20x16 factory grid layouts (walls, shelves, cold storage,
   cooler door, forklift home, separate forklift vs. human walkways, docks)
2. Live SKU inventory balances, scanned inflow/outflow counts & velocity
3. Real-time smartphone QR scan events (RECEIVE / DISPATCH)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Any
import pandas as pd


logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DATA_PROCESSED = ROOT_DIR / "data" / "processed"


def _resolve_db_path() -> tuple[Path, bool]:
    env_db = (os.getenv("MYCOSLOT_DB_PATH") or "").strip()
    if env_db:
        return Path(env_db), False
    default_dir = ROOT_DIR / "data"
    if default_dir.exists() and os.access(default_dir, os.W_OK):
        return default_dir / "mycoslot.db", False
    fb = Path(tempfile.gettempdir()) / "mycoslot.db"
    logger.warning(
        "SQLite falling back to ephemeral temp directory: %s (set MYCOSLOT_DB_PATH for persistent storage)",
        fb,
    )
    return fb, True


DB_PATH, DB_IS_EPHEMERAL_FALLBACK = _resolve_db_path()

GRID_ROWS = 16
GRID_COLS = 20
CELL_SIZE_M = 5.0

VALID_CELL_TYPES = {
    "EMPTY",
    "WALL",
    "SHELF",
    "COLD_STORAGE",
    "COOLER_DOOR",
    "FORKLIFT_PATH",
    "HUMAN_PATH",
    "FORKLIFT_HOME",
    "DOCK_IN",
    "DOCK_OUT",
}


def _make_blank_grid() -> list[list[str]]:
    g = [["EMPTY" for _ in range(GRID_COLS)] for _ in range(GRID_ROWS)]
    for c in range(GRID_COLS):
        g[0][c] = "WALL"
        g[GRID_ROWS - 1][c] = "WALL"
    for r in range(GRID_ROWS):
        g[r][0] = "WALL"
        g[r][GRID_COLS - 1] = "WALL"
    return g


def _build_standard_urban_dc() -> list[list[str]]:
    g = _make_blank_grid()
    # Receiving & Dispatch docks on West perimeter wall (opening onto c=1 dock spine)
    g[2][0] = "DOCK_IN"
    g[3][0] = "DOCK_IN"
    g[12][0] = "DOCK_OUT"
    g[13][0] = "DOCK_OUT"

    # West dock loading apron (c=1 continuous north-south) & South-West spine (c=2)
    for r in range(1, 15):
        g[r][1] = "FORKLIFT_PATH"
    for r in range(7, 15):
        g[r][2] = "FORKLIFT_PATH"

    # Main horizontal Forklift cross-aisles (r=7 and r=14 across floor)
    for c in range(1, 19):
        g[7][c] = "FORKLIFT_PATH"
        g[14][c] = "FORKLIFT_PATH"

    # Forklift parking / charging bay adjacent to dispatch apron
    g[14][1] = "FORKLIFT_HOME"

    # Cold Room (North-West quadrant): 100% enclosed by outer wall r=0 + interior walls c=2, c=7, r=6
    for r in range(1, 6):
        g[r][2] = "WALL"
        g[r][7] = "WALL"
        for c in range(3, 7):
            g[r][c] = "COLD_STORAGE"
    for c in range(2, 8):
        g[6][c] = "WALL"
    # Single sealed Cooler Door facing directly onto wide Forklift cross-aisle r=7
    g[6][5] = "COOLER_DOOR"

    # Near-Dispatch Quick-Pick Shelf Zone (South-West quadrant): 2-deep racks, 0 blocked cells
    for c in range(2, 8):
        g[8][c] = "FORKLIFT_PATH"
        g[13][c] = "FORKLIFT_PATH"
    for r in range(9, 13):
        for c in (3, 4):
            g[r][c] = "SHELF"
        g[r][5] = "FORKLIFT_PATH"
        g[r][6] = "SHELF"
        g[r][7] = "HUMAN_PATH"

    # North perimeter aisle above back storage racks (c=8..18)
    for c in range(8, 19):
        g[1][c] = "FORKLIFT_PATH"

    # Back Storage Aisles: alternate SHELF, FORKLIFT_PATH (wide), and HUMAN_PATH (narrow shortcuts)
    col_roles = {
        8: "SHELF",
        9: "FORKLIFT_PATH",
        10: "SHELF",
        11: "HUMAN_PATH",
        12: "SHELF",
        13: "FORKLIFT_PATH",
        14: "SHELF",
        15: "HUMAN_PATH",
        16: "SHELF",
        17: "FORKLIFT_PATH",
        18: "SHELF",
    }
    for r in range(2, 14):
        if r == 7:
            continue
        for c, role in col_roles.items():
            if r in (4, 10) and role == "SHELF":
                # Narrow human cross-shortcuts cutting across long back racks
                g[r][c] = "HUMAN_PATH"
            else:
                g[r][c] = role
    return g


def _build_l_shaped_factory() -> list[list[str]]:
    g = _build_standard_urban_dc()
    # Structural North-East L-wall obstacle (cold room in NW remains 100% sealed)
    for r in range(1, 7):
        for c in range(15, 19):
            g[r][c] = "WALL"
    # Keep wide forklift perimeter clean around the L-wall (c=13 & cross-aisle r=7)
    for r in range(1, 7):
        g[r][13] = "FORKLIFT_PATH"
    for c in range(1, 19):
        g[7][c] = "FORKLIFT_PATH"
    return g


def _build_cold_heavy_depot() -> list[list[str]]:
    g = _build_standard_urban_dc()
    # Expanded North Cold Room (c=3..9): 100% enclosed by outer wall r=0 + interior walls c=2, c=10, r=6
    for r in range(1, 6):
        g[r][2] = "WALL"
        g[r][10] = "WALL"
        for c in range(3, 10):
            g[r][c] = "COLD_STORAGE"
    for c in range(2, 11):
        g[6][c] = "WALL"
    # Two sealed Cooler Doors opening onto the main Forklift cross-aisle r=7
    g[6][5] = "COOLER_DOOR"
    g[6][8] = "COOLER_DOOR"
    # Wide Forklift aisle right outside East Cold Wall (c=11) so shelves at c=12 stay 2-sided
    for r in range(1, 14):
        if r != 7:
            g[r][11] = "FORKLIFT_PATH"
    return g


def get_layout_templates() -> list[dict[str, Any]]:
    return [
        {
            "template_id": "standard_urban_dc",
            "name": "Standard 8,000 m² Urban DC",
            "description": "West docks, sealed NW Cold Room + Cooler Door, wide forklift spines & 0 blocked bays.",
            "rows": GRID_ROWS,
            "cols": GRID_COLS,
            "cell_size_m": CELL_SIZE_M,
            "grid": _build_standard_urban_dc(),
        },
        {
            "template_id": "l_shaped_factory",
            "name": "L-Shaped Manufacturing Warehouse",
            "description": "Sealed NW Cold Room + structural NE L-wall forcing realistic forklift & picker detours.",
            "rows": GRID_ROWS,
            "cols": GRID_COLS,
            "cell_size_m": CELL_SIZE_M,
            "grid": _build_l_shaped_factory(),
        },
        {
            "template_id": "cold_heavy_depot",
            "name": "Cold-Heavy Perishable Depot",
            "description": "Expanded sealed Cold Room with dual cooler doors opening onto main forklift cross-aisle.",
            "rows": GRID_ROWS,
            "cols": GRID_COLS,
            "cell_size_m": CELL_SIZE_M,
            "grid": _build_cold_heavy_depot(),
        },
    ]


_INITIALIZED_DB_PATH: str | None = None


def _get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def init_db(force: bool = False) -> None:
    """Create SQLite tables, indexes, and seed initial layout & 4,000 SKUs once per DB file."""
    global _INITIALIZED_DB_PATH
    db_key = str(DB_PATH)
    if not force and _INITIALIZED_DB_PATH == db_key and DB_PATH.exists():
        return

    conn = _get_conn()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS warehouse_layouts (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                location_id TEXT NOT NULL,
                rows INTEGER NOT NULL,
                cols INTEGER NOT NULL,
                cell_size_m REAL NOT NULL,
                grid_json TEXT NOT NULL,
                shelf_meta_json TEXT NOT NULL DEFAULT '{}',
                profile_json TEXT NOT NULL DEFAULT '{}',
                setup_complete INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            )
            """
        )
        # Safe schema migration for existing SQLite databases
        cols_info = {
            r[1] for r in cur.execute("PRAGMA table_info(warehouse_layouts)").fetchall()
        }
        if "shelf_meta_json" not in cols_info:
            cur.execute(
                "ALTER TABLE warehouse_layouts ADD COLUMN shelf_meta_json TEXT NOT NULL DEFAULT '{}'"
            )
        if "profile_json" not in cols_info:
            cur.execute(
                "ALTER TABLE warehouse_layouts ADD COLUMN profile_json TEXT NOT NULL DEFAULT '{}'"
            )

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS recommendations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rec_key TEXT UNIQUE NOT NULL,
                rec_type TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL,
                sku_id TEXT,
                family TEXT,
                action_payload_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'PENDING',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS inventory_items (
                sku_id TEXT PRIMARY KEY,
                sku_name TEXT NOT NULL,
                family TEXT NOT NULL,
                zone TEXT NOT NULL,
                temp_zone TEXT NOT NULL,
                aisle_id INTEGER NOT NULL,
                bin_id TEXT NOT NULL,
                x REAL NOT NULL,
                y REAL NOT NULL,
                stock_qty INTEGER NOT NULL,
                pallet_case_pack INTEGER NOT NULL,
                days_to_expiry INTEGER,
                base_daily_demand REAL NOT NULL,
                scanned_out_today INTEGER NOT NULL DEFAULT 0,
                scanned_in_today INTEGER NOT NULL DEFAULT 0,
                scan_error_rate REAL NOT NULL,
                unit_value_usd REAL NOT NULL,
                lead_time_days INTEGER NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS scan_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku_id TEXT NOT NULL,
                sku_name TEXT NOT NULL,
                action TEXT NOT NULL,
                qty INTEGER NOT NULL,
                new_stock_qty INTEGER NOT NULL,
                scanned_at TEXT NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS app_kv_state (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        cur.execute("CREATE INDEX IF NOT EXISTS idx_inv_family_zone ON inventory_items(family, zone)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_scans_sku_time ON scan_events(sku_id, scanned_at)")

        # Seed default layout if missing (setup_complete=0 so first-time user sees onramp)
        row = cur.execute("SELECT id FROM warehouse_layouts WHERE id = 1").fetchone()
        now_iso = datetime.now(timezone.utc).isoformat()
        if row is None:
            tpl = get_layout_templates()[0]
            cur.execute(
                """
                INSERT INTO warehouse_layouts (id, name, location_id, rows, cols, cell_size_m, grid_json, setup_complete, updated_at)
                VALUES (1, ?, 'colombo_kelaniya', ?, ?, ?, ?, 0, ?)
                """,
                (tpl["name"], GRID_ROWS, GRID_COLS, CELL_SIZE_M, json.dumps(tpl["grid"]), now_iso),
            )

        # Seed inventory_items from parquet if empty
        cnt = cur.execute("SELECT COUNT(*) FROM inventory_items").fetchone()[0]
        if cnt == 0:
            parquet_path = DATA_PROCESSED / "sku_catalog.parquet"
            if parquet_path.exists():
                df = pd.read_parquet(parquet_path)
                records = []
                for r in df.to_dict("records"):
                    records.append(
                        (
                            r["sku_id"],
                            r["sku_name"],
                            r["family"],
                            r["zone"],
                            r["temp_zone"],
                            int(r["aisle_id"]),
                            r["bin_id"],
                            float(r["x"]),
                            float(r["y"]),
                            int(r["stock_qty"]),
                            int(r["pallet_case_pack"]),
                            None if pd.isna(r.get("days_to_expiry")) else int(r["days_to_expiry"]),
                            float(r["base_daily_demand"]),
                            0,
                            0,
                            float(r["scan_error_rate"]),
                            float(r["unit_value_usd"]),
                            int(r["lead_time_days"]),
                            now_iso,
                        )
                    )
                cur.executemany(
                    """
                    INSERT INTO inventory_items (
                        sku_id, sku_name, family, zone, temp_zone, aisle_id, bin_id,
                        x, y, stock_qty, pallet_case_pack, days_to_expiry,
                        base_daily_demand, scanned_out_today, scanned_in_today,
                        scan_error_rate, unit_value_usd, lead_time_days, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    records,
                )
        conn.commit()
        _INITIALIZED_DB_PATH = db_key
    finally:
        conn.close()


def get_kv_state(key: str, default: Any = None) -> Any:
    init_db()
    conn = _get_conn()
    try:
        row = conn.execute("SELECT value_json FROM app_kv_state WHERE key = ?", (key,)).fetchone()
        if not row:
            return default
        return json.loads(row["value_json"])
    finally:
        conn.close()


def set_kv_state(key: str, value: Any) -> None:
    init_db()
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO app_kv_state (key, value_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
            """,
            (key, json.dumps(value), now_iso),
        )
        conn.commit()
    finally:
        conn.close()


def clear_kv_state(*keys: str) -> None:
    init_db()
    conn = _get_conn()
    try:
        if keys:
            placeholders = ",".join("?" for _ in keys)
            conn.execute(f"DELETE FROM app_kv_state WHERE key IN ({placeholders})", tuple(keys))
        else:
            conn.execute("DELETE FROM app_kv_state")
        conn.commit()
    finally:
        conn.close()


def get_active_layout() -> dict[str, Any]:
    init_db()
    conn = _get_conn()
    try:
        row = conn.execute("SELECT * FROM warehouse_layouts WHERE id = 1").fetchone()
        raw_shelf_meta = row["shelf_meta_json"] if "shelf_meta_json" in row.keys() else "{}"
        raw_profile = row["profile_json"] if "profile_json" in row.keys() else "{}"
        default_profile = {"forklift_count": 2, "worker_count": 8, "shift_hours": 8}
        parsed_profile = {**default_profile, **(json.loads(raw_profile or "{}"))}
        return {
            "name": row["name"],
            "location_id": row["location_id"],
            "rows": int(row["rows"]),
            "cols": int(row["cols"]),
            "cell_size_m": float(row["cell_size_m"]),
            "grid": json.loads(row["grid_json"]),
            "shelf_meta": json.loads(raw_shelf_meta or "{}"),
            "profile": parsed_profile,
            "setup_complete": bool(row["setup_complete"]),
            "updated_at": row["updated_at"],
        }
    finally:
        conn.close()


def save_layout(
    grid: list[list[str]],
    name: str = "Custom Factory Layout",
    location_id: str = "colombo_kelaniya",
    setup_complete: bool = True,
    shelf_meta: dict[str, Any] | None = None,
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    init_db()
    if len(grid) != GRID_ROWS or any(len(r) != GRID_COLS for r in grid):
        raise ValueError(f"Layout grid must be {GRID_ROWS}x{GRID_COLS}.")
    for r in grid:
        for cell in r:
            if cell not in VALID_CELL_TYPES:
                raise ValueError(f"Unsupported cell type: {cell}")

    existing = get_active_layout()
    eff_shelf_meta = existing.get("shelf_meta", {}) if shelf_meta is None else shelf_meta
    eff_profile = existing.get("profile", {}) if profile is None else profile

    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _get_conn()
    try:
        conn.execute(
            """
            UPDATE warehouse_layouts
            SET name = ?, location_id = ?, grid_json = ?, shelf_meta_json = ?, profile_json = ?, setup_complete = ?, updated_at = ?
            WHERE id = 1
            """,
            (
                name,
                location_id,
                json.dumps(grid),
                json.dumps(eff_shelf_meta),
                json.dumps(eff_profile),
                1 if setup_complete else 0,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return get_active_layout()


def get_inventory_summary() -> dict[str, Any]:
    """Return high-level stock statistics & editable table rows for Setup Slide 2."""
    init_db()
    conn = _get_conn()
    try:
        agg = conn.execute(
            """
            SELECT
                COUNT(*) AS total_skus,
                COALESCE(SUM(stock_qty), 0) AS total_units,
                SUM(CASE WHEN temp_zone = 'CHILLED' THEN 1 ELSE 0 END) AS chilled_skus,
                SUM(CASE WHEN temp_zone != 'CHILLED' THEN 1 ELSE 0 END) AS ambient_skus
            FROM inventory_items
            """
        ).fetchone()
        fam_rows = conn.execute(
            """
            SELECT family, COUNT(*) AS sku_count, COALESCE(SUM(stock_qty), 0) AS units,
                   ROUND(AVG(base_daily_demand), 1) AS avg_daily_demand
            FROM inventory_items
            GROUP BY family
            ORDER BY units DESC
            """
        ).fetchall()
        top_rows = conn.execute(
            """
            SELECT sku_id, sku_name, family, temp_zone, zone, bin_id, stock_qty,
                   base_daily_demand, scanned_out_today, unit_value_usd, lead_time_days
            FROM inventory_items
            ORDER BY (scanned_out_today * 2 + base_daily_demand) DESC
            LIMIT 16
            """
        ).fetchall()
        return {
            "total_skus": int(agg["total_skus"]),
            "total_units": int(agg["total_units"]),
            "chilled_skus": int(agg["chilled_skus"] or 0),
            "ambient_skus": int(agg["ambient_skus"] or 0),
            "families": [dict(r) for r in fam_rows],
            "top_items": [dict(r) for r in top_rows],
        }
    finally:
        conn.close()


def upsert_inventory_table_items(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Upsert manually entered stock table items into SQLite inventory_items."""
    init_db()
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _get_conn()
    try:
        cur = conn.cursor()
        for idx, item in enumerate(items):
            sku_name = str(item.get("sku_name", "")).strip()
            if not sku_name:
                continue
            raw_id = str(item.get("sku_id") or "").strip()
            digest = hashlib.md5(sku_name.lower().encode("utf-8")).hexdigest()[:6].upper()
            sku_id = raw_id or f"USR-{digest}"
            family = str(item.get("family", "DRY_RATIONS")).strip().upper() or "DRY_RATIONS"
            temp_zone = "CHILLED" if str(item.get("temp_zone", "AMBIENT")).upper() == "CHILLED" else "AMBIENT"
            stock_qty = max(0, int(item.get("stock_qty", 40)))
            daily_demand = max(0.5, float(item.get("base_daily_demand", 8.0)))
            zone = "COLD_PERISHABLE" if temp_zone == "CHILLED" else ("STATIC_FAST_A" if daily_demand >= 20 else "STATIC_BC_CORE")
            bin_id = str(item.get("bin_id", "")).strip() or f"USR-{idx + 1:02d}"

            existing = cur.execute("SELECT sku_id FROM inventory_items WHERE sku_id = ?", (sku_id,)).fetchone()
            if existing:
                cur.execute(
                    """
                    UPDATE inventory_items
                    SET sku_name = ?, family = ?, zone = ?, temp_zone = ?, stock_qty = ?,
                        base_daily_demand = ?, updated_at = ?
                    WHERE sku_id = ?
                    """,
                    (sku_name, family, zone, temp_zone, stock_qty, daily_demand, now_iso, sku_id),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO inventory_items (
                        sku_id, sku_name, family, zone, temp_zone, aisle_id, bin_id,
                        x, y, stock_qty, pallet_case_pack, days_to_expiry,
                        base_daily_demand, scanned_out_today, scanned_in_today,
                        scan_error_rate, unit_value_usd, lead_time_days, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 4, ?, 45.0, 40.0, ?, 12, ?, ?, 0, 0, 0.01, 3.5, 3, ?)
                    """,
                    (
                        sku_id,
                        sku_name,
                        family,
                        zone,
                        temp_zone,
                        bin_id,
                        stock_qty,
                        14 if temp_zone == "CHILLED" else None,
                        daily_demand,
                        now_iso,
                    ),
                )
        conn.commit()
    finally:
        conn.close()
    return get_inventory_summary()


def sync_recommendations(recs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Upsert active recommendations while preserving user APPLIED/DISMISSED choices."""
    init_db()
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _get_conn()
    try:
        cur = conn.cursor()
        for rec in recs:
            rec_key = str(rec["rec_key"])
            existing = cur.execute(
                "SELECT id, status FROM recommendations WHERE rec_key = ?", (rec_key,)
            ).fetchone()
            payload_str = json.dumps(rec.get("action_payload", {}))
            if existing is None:
                cur.execute(
                    """
                    INSERT INTO recommendations (
                        rec_key, rec_type, title, summary, sku_id, family,
                        action_payload_json, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?)
                    """,
                    (
                        rec_key,
                        rec["rec_type"],
                        rec["title"],
                        rec["summary"],
                        rec.get("sku_id"),
                        rec.get("family"),
                        payload_str,
                        now_iso,
                        now_iso,
                    ),
                )
            elif existing["status"] == "PENDING":
                cur.execute(
                    """
                    UPDATE recommendations
                    SET title = ?, summary = ?, action_payload_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (rec["title"], rec["summary"], payload_str, now_iso, existing["id"]),
                )
        conn.commit()
    finally:
        conn.close()
    return get_recommendations()


def get_recommendations(include_resolved: bool = True) -> list[dict[str, Any]]:
    init_db()
    conn = _get_conn()
    try:
        if include_resolved:
            rows = conn.execute(
                """
                SELECT * FROM recommendations
                ORDER BY CASE WHEN status = 'PENDING' THEN 0 ELSE 1 END, id DESC
                LIMIT 25
                """
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM recommendations WHERE status = 'PENDING' ORDER BY id DESC LIMIT 20"
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["action_payload"] = json.loads(d.pop("action_payload_json", "{}") or "{}")
            out.append(d)
        return out
    finally:
        conn.close()


def update_recommendation_status(rec_id: int, status: str) -> dict[str, Any]:
    """Mark a recommendation APPLIED or DISMISSED and persist layout/SKU updates when applied."""
    init_db()
    status_up = status.strip().upper()
    if status_up not in {"APPLIED", "DISMISSED"}:
        raise ValueError("Status must be APPLIED or DISMISSED.")
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _get_conn()
    try:
        row = conn.execute("SELECT * FROM recommendations WHERE id = ?", (int(rec_id),)).fetchone()
        if row is None:
            raise KeyError(f"Recommendation not found: {rec_id}")
        conn.execute(
            "UPDATE recommendations SET status = ?, updated_at = ? WHERE id = ?",
            (status_up, now_iso, int(rec_id)),
        )
        if status_up == "APPLIED" and row["rec_type"] == "LAYOUT_SHIFT" and row["sku_id"]:
            conn.execute(
                "UPDATE inventory_items SET zone = 'STATIC_FAST_A', updated_at = ? WHERE sku_id = ?",
                (now_iso, row["sku_id"]),
            )
        conn.commit()
        updated = conn.execute("SELECT * FROM recommendations WHERE id = ?", (int(rec_id),)).fetchone()
        res = dict(updated)
        res["action_payload"] = json.loads(res.pop("action_payload_json", "{}") or "{}")
        return res
    finally:
        conn.close()


def reset_full_setup() -> dict[str, Any]:
    """Reset warehouse layout, shelf overrides, scans, recommendations & stock back to fresh first-time state."""
    init_db()
    tpl = get_layout_templates()[0]
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _get_conn()
    try:
        conn.execute(
            """
            UPDATE warehouse_layouts
            SET name = ?, location_id = 'colombo_kelaniya', grid_json = ?,
                shelf_meta_json = '{}', profile_json = '{}', setup_complete = 0, updated_at = ?
            WHERE id = 1
            """,
            (tpl["name"], json.dumps(tpl["grid"]), now_iso),
        )
        conn.execute("DELETE FROM recommendations")
        conn.execute("DELETE FROM scan_events")
        conn.execute("DELETE FROM inventory_items")
        conn.execute("DELETE FROM app_kv_state")
        conn.commit()
    finally:
        conn.close()
    init_db(force=True)
    return get_active_layout()


def _ensure_today_scan_counters(conn: sqlite3.Connection, commit_if_reset: bool = True) -> str:
    """Reset scanned_out_today / scanned_in_today cleanly when the UTC calendar date rolls over."""
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    row = conn.execute("SELECT value_json FROM app_kv_state WHERE key = 'scan_counters_date'").fetchone()
    stored_date: str | None = None
    if row:
        try:
            stored_date = json.loads(row["value_json"])
        except Exception:
            stored_date = None
    if stored_date != today_utc:
        conn.execute(
            "UPDATE inventory_items SET scanned_out_today = 0, scanned_in_today = 0 "
            "WHERE scanned_out_today != 0 OR scanned_in_today != 0"
        )
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO app_kv_state (key, value_json, updated_at)
            VALUES ('scan_counters_date', ?, ?)
            ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
            """,
            (json.dumps(today_utc), now_iso),
        )
        if commit_if_reset:
            conn.commit()
    return today_utc


def get_inventory_records() -> list[dict[str, Any]]:
    init_db()
    conn = _get_conn()
    try:
        _ensure_today_scan_counters(conn, commit_if_reset=True)
        rows = conn.execute("SELECT * FROM inventory_items").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_recent_family_dispatch_totals(days: int = 14) -> dict[str, list[float]]:
    """Aggregate daily DISPATCH quantities per category from recent QR scan_events."""
    init_db()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, int(days)))).strftime("%Y-%m-%d")
    conn = _get_conn()
    try:
        rows = conn.execute(
            """
            SELECT i.family AS family, substr(s.scanned_at, 1, 10) AS scan_day, SUM(s.qty) AS total_qty
            FROM scan_events s
            JOIN inventory_items i ON i.sku_id = s.sku_id
            WHERE s.action = 'DISPATCH' AND substr(s.scanned_at, 1, 10) >= ?
            GROUP BY i.family, scan_day
            ORDER BY scan_day ASC
            """,
            (cutoff,),
        ).fetchall()
        by_fam: dict[str, list[float]] = {}
        for r in rows:
            by_fam.setdefault(str(r["family"]), []).append(float(r["total_qty"]))
        return by_fam
    finally:
        conn.close()


def overlay_csv_into_db(rows: list[dict[str, Any]]) -> None:
    """Update or insert uploaded CSV inventory records into SQLite."""
    init_db()
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _get_conn()
    try:
        cur = conn.cursor()
        for r in rows:
            existing = cur.execute(
                "SELECT sku_id FROM inventory_items WHERE sku_id = ?", (r["sku_id"],)
            ).fetchone()
            if existing:
                cur.execute(
                    """
                    UPDATE inventory_items
                    SET stock_qty = ?, scan_error_rate = ?, days_to_expiry = COALESCE(?, days_to_expiry), updated_at = ?
                    WHERE sku_id = ?
                    """,
                    (int(r["stock_qty"]), float(r["scan_error_rate"]), r.get("days_to_expiry"), now_iso, r["sku_id"]),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO inventory_items (
                        sku_id, sku_name, family, zone, temp_zone, aisle_id, bin_id,
                        x, y, stock_qty, pallet_case_pack, days_to_expiry,
                        base_daily_demand, scanned_out_today, scanned_in_today,
                        scan_error_rate, unit_value_usd, lead_time_days, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 6.5, 0, 0, ?, ?, 3, ?)
                    """,
                    (
                        r["sku_id"],
                        r["sku_name"],
                        r["family"],
                        r["zone"],
                        r["temp_zone"],
                        int(r["aisle_id"]),
                        r["bin_id"],
                        float(r["x"]),
                        float(r["y"]),
                        int(r["stock_qty"]),
                        int(r["pallet_case_pack"]),
                        r.get("days_to_expiry"),
                        float(r["scan_error_rate"]),
                        float(r["unit_value_usd"]),
                        now_iso,
                    ),
                )
        conn.commit()
    finally:
        conn.close()


def replace_inventory_with_flow_items(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Replace SQLite inventory_items with analyzed SKUs from an uploaded Annual Stock Flow CSV."""
    init_db()
    if not items:
        return get_inventory_summary()
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = _get_conn()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM inventory_items")
        cur.execute("DELETE FROM scan_events")
        records = [
            (
                r["sku_id"],
                r["sku_name"],
                r["family"],
                r["zone"],
                r["temp_zone"],
                int(r["aisle_id"]),
                r["bin_id"],
                float(r["x"]),
                float(r["y"]),
                int(r["stock_qty"]),
                max(1, int(r.get("pallet_case_pack", 12))),
                r.get("days_to_expiry"),
                float(r["base_daily_demand"]),
                0,
                0,
                float(r.get("scan_error_rate", 0.012)),
                float(r.get("unit_value_usd", 2.5)),
                max(1, int(r.get("lead_time_days", 3))),
                now_iso,
            )
            for r in items
        ]
        cur.executemany(
            """
            INSERT INTO inventory_items (
                sku_id, sku_name, family, zone, temp_zone, aisle_id, bin_id,
                x, y, stock_qty, pallet_case_pack, days_to_expiry,
                base_daily_demand, scanned_out_today, scanned_in_today,
                scan_error_rate, unit_value_usd, lead_time_days, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            records,
        )
        conn.commit()
    finally:
        conn.close()
    return get_inventory_summary()


def reset_inventory_from_parquet() -> None:
    """Restore SQLite inventory table cleanly from base sku_catalog.parquet."""
    init_db()
    conn = _get_conn()
    try:
        conn.execute("DELETE FROM inventory_items")
        conn.execute("DELETE FROM scan_events")
        conn.commit()
    finally:
        conn.close()
    init_db(force=True)


def record_qr_scan(
    sku_id: str,
    action: str,
    qty: int = 12,
    client_scan_id: str | None = None,
) -> dict[str, Any]:
    """Process a real smartphone QR scan (RECEIVE or DISPATCH) atomically in SQLite."""
    init_db()
    clean_id = sku_id.strip()
    if clean_id.upper().startswith("MYCO:"):
        clean_id = clean_id.split(":", 1)[1].strip()
    # Support pipe format if scanned from shift QR
    if "|" in clean_id:
        parts = clean_id.split("|")
        if len(parts) >= 3:
            clean_id = parts[2].strip()

    action_up = action.strip().upper()
    if action_up not in {"RECEIVE", "DISPATCH"}:
        raise ValueError("Scan action must be RECEIVE or DISPATCH.")
    qty_i = max(1, int(qty))

    conn = _get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        _ensure_today_scan_counters(conn, commit_if_reset=False)

        row = conn.execute("SELECT * FROM inventory_items WHERE sku_id = ?", (clean_id,)).fetchone()
        if row is None:
            conn.rollback()
            raise KeyError(f"Unknown SKU ID scanned: {clean_id}")

        clean_client_id = (client_scan_id or "").strip()
        if clean_client_id:
            kv_row = conn.execute(
                "SELECT value_json FROM app_kv_state WHERE key = 'recent_client_scan_ids'"
            ).fetchone()
            recent_ids: list[str] = []
            if kv_row:
                try:
                    loaded = json.loads(kv_row["value_json"])
                    if isinstance(loaded, list):
                        recent_ids = [str(x) for x in loaded]
                except Exception:
                    recent_ids = []
            if clean_client_id in recent_ids:
                conn.rollback()
                return {
                    "scan_id": 0,
                    "sku_id": clean_id,
                    "sku_name": row["sku_name"],
                    "family": row["family"],
                    "action": action_up,
                    "qty": 0,
                    "requested_qty": qty_i,
                    "old_stock_qty": int(row["stock_qty"]),
                    "new_stock_qty": int(row["stock_qty"]),
                    "scanned_out_today": int(row["scanned_out_today"]),
                    "scanned_in_today": int(row["scanned_in_today"]),
                    "updated_daily_demand": round(
                        0.75 * float(row["base_daily_demand"]) + 0.25 * float(row["scanned_out_today"]), 2
                    ),
                    "scanned_at": row["updated_at"],
                    "deduplicated": True,
                }

        old_stock = int(row["stock_qty"])
        old_demand = float(row["base_daily_demand"])
        old_out = int(row["scanned_out_today"])
        old_in = int(row["scanned_in_today"])

        if action_up == "RECEIVE":
            actual_qty = qty_i
            new_stock = old_stock + actual_qty
            new_in = old_in + actual_qty
            new_out = old_out
        else:
            if old_stock <= 0:
                conn.rollback()
                raise ValueError(f"Cannot dispatch {clean_id}: current live stock is 0 units.")
            actual_qty = min(qty_i, old_stock)
            new_stock = old_stock - actual_qty
            new_in = old_in
            new_out = old_out + actual_qty

        # Keep base_daily_demand un-ratcheted; blend today's daily total ephemerally at read/forecast time
        observed_daily_demand = round(0.75 * old_demand + 0.25 * new_out, 2)
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            UPDATE inventory_items
            SET stock_qty = ?, scanned_out_today = ?, scanned_in_today = ?, updated_at = ?
            WHERE sku_id = ?
            """,
            (new_stock, new_out, new_in, now_iso, clean_id),
        )
        cur = conn.execute(
            """
            INSERT INTO scan_events (sku_id, sku_name, action, qty, new_stock_qty, scanned_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (clean_id, row["sku_name"], action_up, actual_qty, new_stock, now_iso),
        )
        if clean_client_id:
            recent_ids.append(clean_client_id)
            conn.execute(
                """
                INSERT INTO app_kv_state (key, value_json, updated_at)
                VALUES ('recent_client_scan_ids', ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
                """,
                (json.dumps(recent_ids[-32:]), now_iso),
            )
        conn.commit()
        return {
            "scan_id": cur.lastrowid,
            "sku_id": clean_id,
            "sku_name": row["sku_name"],
            "family": row["family"],
            "action": action_up,
            "qty": actual_qty,
            "requested_qty": qty_i,
            "old_stock_qty": old_stock,
            "new_stock_qty": new_stock,
            "scanned_out_today": new_out,
            "scanned_in_today": new_in,
            "updated_daily_demand": observed_daily_demand,
            "scanned_at": now_iso,
        }
    finally:
        conn.close()


def get_recent_scans(limit: int = 20) -> dict[str, Any]:
    init_db()
    safe_limit = max(1, min(200, int(limit)))
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM scan_events ORDER BY id DESC LIMIT ?", (safe_limit,)
        ).fetchall()
        total = conn.execute("SELECT COUNT(*) FROM scan_events").fetchone()[0]
        last_id = rows[0]["id"] if rows else 0
        return {
            "scan_count": int(total),
            "last_scan_id": int(last_id),
            "recent_scans": [dict(r) for r in rows],
        }
    finally:
        conn.close()


def get_catalog_qr_samples(limit: int = 16) -> list[dict[str, Any]]:
    """Return representative SKUs across families for the desktop Product QR sheet."""
    init_db()
    safe_limit = max(1, min(100, int(limit)))
    conn = _get_conn()
    try:
        rows = conn.execute(
            """
            SELECT sku_id, sku_name, family, temp_zone, bin_id, stock_qty, scanned_out_today, scanned_in_today, base_daily_demand
            FROM inventory_items
            ORDER BY (scanned_out_today * 5 + base_daily_demand) DESC
            LIMIT ?
            """,
            (safe_limit * 3,),
        ).fetchall()
        # Pick diverse families so demo covers Rain Gear, Cold Dairy, Fast Staples, etc.
        picked: list[dict[str, Any]] = []
        seen_fams: dict[str, int] = {}
        for r in rows:
            d = dict(r)
            f = d["family"]
            if seen_fams.get(f, 0) < 2:
                picked.append(
                    {
                        **d,
                        "qr_code_value": f"MYCO:{d['sku_id']}",
                    }
                )
                seen_fams[f] = seen_fams.get(f, 0) + 1
            if len(picked) >= safe_limit:
                break
        return picked
    finally:
        conn.close()
