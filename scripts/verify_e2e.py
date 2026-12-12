"""End-to-end API & Static SPA Verifier for MycoSlot Warehouse AI."""

from __future__ import annotations

import sys
from pathlib import Path
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.api.main import app


def main() -> None:
    client = TestClient(app)

    r_health = client.get("/api/health")
    assert r_health.status_code == 200, r_health.text
    health = r_health.json()
    assert health["models_ready"] is True
    assert health["data_ready"] is True
    assert health["frontend_built"] is True

    assert client.get("/api/locations").status_code == 200
    assert len(client.get("/api/news").json()["signals"]) >= 3
    assert len(client.get("/api/layout/templates").json()["templates"]) == 3
    assert len(client.get("/api/qr/catalog-codes").json()["items"]) >= 4

    # 1. Start from clean baseline and verify 1-day rain suppression (no moves on 1-day shower)
    assert client.post("/api/setup/reset").status_code == 200
    r_1day = client.post(
        "/api/plan",
        json={"location_id": "colombo_kelaniya", "weather_profile": "rain_today_only", "active_signal_ids": []},
    )
    assert r_1day.status_code == 200
    assert r_1day.json()["summary_kpis"]["total_layout_updates"] == 0

    # 2. Verify QR scan updates SQLite stock & plan reflects it
    r_scan = client.post("/api/qr/scan", json={"sku_id": "MYCO:LK-B-3000", "action": "DISPATCH", "qty": 12})
    assert r_scan.status_code == 200
    assert r_scan.json()["scanned_out_today"] >= 12

    # 3. Verify approaching season proactive staging + trip efficiency on painted grid
    r_app = client.post(
        "/api/plan",
        json={"location_id": "colombo_kelaniya", "weather_profile": "approaching_monsoon", "max_rearrangements": 8},
    )
    assert r_app.status_code == 200
    p = r_app.json()
    k = p["summary_kpis"]
    assert k["total_layout_updates"] >= 10
    assert k["aisle_conflicts"] == 0
    assert k["aisle_wait_minutes"] == 0.0
    assert k["deadhead_saved_pct"] > 0.0
    assert len(p["fast_selling_products"]) >= 5
    assert len(p["demand_purchase_plan"]) >= 15

    # 4. Verify 365-day Sri Lankan annual flow CSV analysis & PO export
    r_flow = client.post(
        "/api/load-sample-flow",
        params={"location_id": "colombo_kelaniya", "weather_profile": "sustained_heatwave"},
    )
    assert r_flow.status_code == 200
    assert r_flow.json()["flow_analysis_summary"]["categories_covered"] == 20
    assert client.get("/api/purchase-plan/export").status_code == 200

    # 5. Reset cleanly so first-time layout onramp state is fresh (Slide 1)
    assert client.post("/api/setup/reset").status_code == 200

    assert client.get("/").status_code == 200
    assert client.get("/scan").status_code == 200
    r_fav = client.get("/favicon.svg")
    assert r_fav.status_code == 200 and "<svg" in r_fav.text

    print(
        f"ALL PRODUCT CHECKS PASSED! "
        f"(grid={p['layout_grid']['rows']}x{p['layout_grid']['cols']}, "
        f"updates={k['total_layout_updates']}, deadhead_saved={k['deadhead_saved_pct']}%)"
    )


if __name__ == "__main__":
    main()
