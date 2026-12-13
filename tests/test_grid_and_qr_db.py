"""Tests for SQLite Layout Onramp, Dual-Graph A* Pathfinding, and Live QR Stock Updates."""

from fastapi.testclient import TestClient

from backend.api.main import app
from backend.db.database import (
    get_active_layout,
    get_layout_templates,
    init_db,
    record_qr_scan,
    reset_inventory_from_parquet,
    save_layout,
)
from backend.sensing.live_ai_planner import generate_live_warehouse_plan
from backend.simulator.grid_pathfinder import analyze_shelf_access, find_forklift_path, find_human_path


def test_dual_graph_astar_separates_forklift_and_human_paths():
    tpl = get_layout_templates()[0]
    grid = tpl["grid"]

    # Route from near West main aisle (8, 2) to back shelf (4, 14)
    fl_pts, fl_dist, fl_rcs = find_forklift_path(grid, (8, 2), (4, 14))
    hm_pts, hm_dist, hm_rcs = find_human_path(grid, (8, 2), (4, 14))

    assert len(fl_pts) >= 2 and len(hm_pts) >= 2
    # Forklift MUST NEVER step onto HUMAN_PATH or WALL
    for r, c in fl_rcs[:-1]:
        assert grid[r][c] not in {"WALL", "HUMAN_PATH", "COLD_STORAGE"}
    # Human MUST NEVER step onto WALL
    for r, c in hm_rcs[:-1]:
        assert grid[r][c] != "WALL"
    # Human shortcut path through HUMAN_PATH should be <= forklift detour distance
    assert hm_dist <= fl_dist


def test_sqlite_layout_save_and_qr_scan_updates_stock_and_fast_sellers():
    init_db()
    reset_inventory_from_parquet()
    tpl = get_layout_templates()[1]  # L-shaped factory
    saved = save_layout(tpl["grid"], name="L-Shaped Test Plant", setup_complete=True)
    assert saved["setup_complete"] is True
    assert get_active_layout()["name"] == "L-Shaped Test Plant"

    # Scan RECEIVE (+24) and DISPATCH (-36) via SQLite QR mutation
    rec_in = record_qr_scan("MYCO:LK-B-3000", "RECEIVE", 24)
    assert rec_in["new_stock_qty"] == rec_in["old_stock_qty"] + 24

    rec_out = record_qr_scan("MYCO:LK-B-3000", "DISPATCH", 36)
    assert rec_out["new_stock_qty"] == rec_in["new_stock_qty"] - 36
    assert rec_out["scanned_out_today"] >= 36

    plan = generate_live_warehouse_plan(weather_profile="approaching_monsoon")
    fast_ids = [p["sku_id"] for p in plan["fast_selling_products"]]
    assert "LK-B-3000" in fast_ids
    assert plan["summary_kpis"]["total_scans_logged"] >= 2

    # Restore standard layout & stock cleanly
    std = get_layout_templates()[0]
    save_layout(std["grid"], name=std["name"], setup_complete=False)
    reset_inventory_from_parquet()


def test_shelf_access_modeling_1sided_2sided_and_api_flow():
    tpl = get_layout_templates()[0]
    grid = [row[:] for row in tpl["grid"]]
    # Block one interior shelf cell by surrounding it with walls
    grid[10][12] = "SHELF"
    grid[9][12] = "WALL"
    grid[11][12] = "WALL"
    grid[10][11] = "WALL"
    grid[10][13] = "WALL"

    res = analyze_shelf_access(grid, shelf_meta={"2,8": {"open_sides": ["E"], "access_mode": "ONE_SIDED", "tier": "HEAVY_BASE"}})
    assert res["summary"]["two_sided_count"] >= 1
    assert res["summary"]["blocked_count"] >= 1
    assert res["shelves"]["10,12"]["access_mode"] == "BLOCKED"
    assert res["shelves"]["2,8"]["access_mode"] == "ONE_SIDED"
    assert res["shelves"]["2,8"]["open_sides"] == ["E"]

    # Ensure forklift A* approaches overridden 1-sided shelf from East neighbor (2,9)
    _, _, fl_rcs = find_forklift_path(grid, (1, 9), (2, 8), shelf_meta={"2,8": {"open_sides": ["E"]}})
    assert fl_rcs[-2] == (2, 9)

    client = TestClient(app)
    reset_inventory_from_parquet()
    r_tbl = client.post(
        "/api/inventory/table",
        json={
            "items": [
                {"sku_name": "Monsoon Dome Umbrella", "family": "RAIN_GEAR", "stock_qty": 90, "base_daily_demand": 25.0},
                {"sku_name": "Spring Water 1.5L", "family": "BOTTLED_WATER", "stock_qty": 120, "base_daily_demand": 40.0},
                {"sku_name": "Fresh Curd Pot 500g", "family": "CHILLED_DAIRY", "stock_qty": 60, "base_daily_demand": 18.0, "temp_zone": "CHILLED"},
            ]
        },
    )
    assert r_tbl.status_code == 200
    assert r_tbl.json()["total_skus"] >= 4003

    r_an = client.post("/api/layout/analyze", json={"grid": grid, "shelf_meta": {}})
    assert r_an.status_code == 200
    assert r_an.json()["summary"]["blocked_count"] >= 1

    r_plan = client.post("/api/plan", json={"weather_profile": "sustained_heatwave"})
    assert r_plan.status_code == 200
    recs = r_plan.json().get("recommendations", [])
    assert len(recs) >= 1
    r_app = client.post(f"/api/recommendations/{recs[0]['id']}/apply")
    assert r_app.status_code == 200
    assert r_app.json()["status"] == "APPLIED"
    reset_inventory_from_parquet()


def test_templates_sealed_cold_rooms_zero_blocked_and_multilayer_racks():
    templates = get_layout_templates()
    assert len(templates) == 3

    for tpl in templates:
        grid = tpl["grid"]
        rows, cols = len(grid), len(grid[0])
        # Every COLD_STORAGE cell must be 100% enclosed by COLD_STORAGE, WALL, or COOLER_DOOR
        for r in range(rows):
            for c in range(cols):
                if grid[r][c] == "COLD_STORAGE":
                    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        nr, nc = r + dr, c + dc
                        assert 0 <= nr < rows and 0 <= nc < cols
                        assert grid[nr][nc] in {"COLD_STORAGE", "WALL", "COOLER_DOOR"}, (
                            f"{tpl['template_id']}: exposed COLD_STORAGE at ({r},{c}) -> ({nr},{nc})={grid[nr][nc]}"
                        )
                elif grid[r][c] == "COOLER_DOOR":
                    nbrs = [grid[r + dr][c + dc] for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)) if 0 <= r + dr < rows and 0 <= c + dc < cols]
                    assert "COLD_STORAGE" in nbrs and "FORKLIFT_PATH" in nbrs, (
                        f"{tpl['template_id']}: COOLER_DOOR at ({r},{c}) should connect COLD_STORAGE and FORKLIFT_PATH"
                    )

        analysis = analyze_shelf_access(grid)
        assert analysis["summary"]["blocked_count"] == 0, f"{tpl['template_id']} has blocked shelves"

    # Multi-layer racks require forklift access; a 3-layer rack on a human-only aisle triggers forklift_mismatch
    human_only_grid = [row[:] for row in templates[0]["grid"]]
    # Find a shelf adjacent only to HUMAN_PATH (column 7 / 11 cross or row 4) or test explicit human-only override
    res = analyze_shelf_access(
        human_only_grid,
        shelf_meta={"2,10": {"open_sides": ["E"], "access_mode": "ONE_SIDED", "layers": 3}},
    )
    cell = res["shelves"]["2,10"]
    assert cell["layers"] == 3
    assert cell["needs_forklift"] is True
    assert cell["forklift_mismatch"] is True  # East neighbor col 11 is HUMAN_PATH
    assert res["summary"]["forklift_mismatch_count"] >= 1


def test_qr_dispatch_prevents_phantom_stock_ratchet_and_deduplicates():
    import pytest
    from backend.db.database import get_inventory_records, get_recent_scans

    init_db()
    reset_inventory_from_parquet()
    recs = {r["sku_id"]: r for r in get_inventory_records()}
    target_sku = "LK-B-3000"
    orig_stock = int(recs[target_sku]["stock_qty"])
    orig_base_demand = float(recs[target_sku]["base_daily_demand"])

    # 1. Duplicate client_scan_id must be ignored idempotently
    first = record_qr_scan(target_sku, "DISPATCH", 6, client_scan_id="scan-dedupe-1")
    dup = record_qr_scan(target_sku, "DISPATCH", 6, client_scan_id="scan-dedupe-1")
    assert first["qty"] == 6
    assert dup.get("deduplicated") is True
    assert dup["new_stock_qty"] == first["new_stock_qty"]

    # 2. base_daily_demand in SQLite is NOT permanently ratcheted upward
    recs_after = {r["sku_id"]: r for r in get_inventory_records()}
    assert float(recs_after[target_sku]["base_daily_demand"]) == orig_base_demand

    # 3. Over-dispatching logs only available stock (no phantom units), then rejects empty stock
    big = record_qr_scan(target_sku, "DISPATCH", orig_stock + 500)
    assert big["new_stock_qty"] == 0
    assert big["qty"] == orig_stock - 6
    with pytest.raises(ValueError, match="current live stock is 0"):
        record_qr_scan(target_sku, "DISPATCH", 5)

    # 4. get_recent_scans clamps negative limits safely
    assert len(get_recent_scans(limit=-1)["recent_scans"]) >= 1

    reset_inventory_from_parquet()
